"""Les réglages par défaut du royaume sur les comptes créés par ``partialImport``.

Constaté en production le 2026-12-08 : un compte créé à la validation d'une inscription
n'entrait pas dans « Grp_cicada », groupe par défaut du royaume porteur du rôle
``cicada``, et CICADA refusait la personne. ``POST /users`` pose groupes et rôle par
défaut ; ``partialImport``, seul chemin qui respecte l'``id`` imposé, ne le fait pas.
Reproduit sur ``inscription-test`` (voir ``test_keycloak_integration``).
"""

import io
import json
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from inscriptions.keycloak_client import KeycloakAdminClient, KeycloakAdminError, ReglagesParDefaut
from inscriptions.models import RegistrationRequest
from inscriptions.services import comptes_existants, reglages_par_defaut, workflows
from inscriptions.services.legacy_writer import NouveauRole
from inscriptions.tests.helpers import BaseApiTestCase, make_profile, make_registration

UUID = "3f2b9c10-5d4e-4a7b-8c1d-9e0f1a2b3c4d"
ROLE = {"id": "r-1", "name": "default-roles-essai"}
REGLAGES = ReglagesParDefaut(groupes=(("g-1", "/Grp_cicada"),), role=ROLE)


def reponse(status, payload=None):
    r = mock.MagicMock()
    r.status_code = status
    r.text = json.dumps(payload if payload is not None else {})
    r.json.return_value = payload
    r.headers = {}
    return r


def royaume(default_role=ROLE, groupes=({"id": "g-1", "path": "/Grp_cicada"},), statut_royaume=200, statut_groupes=200):
    """Simule GET <royaume> et GET <royaume>/default-groups."""
    rep_royaume = {"realm": "essai"}
    if default_role:
        rep_royaume["defaultRole"] = {**default_role, "composite": True}

    def get(chemin):
        if chemin == "":
            return reponse(statut_royaume, rep_royaume)
        if chemin == "/default-groups":
            return reponse(statut_groupes, list(groupes))
        raise AssertionError(chemin)

    return get


class LectureDesReglagesTests(SimpleTestCase):
    def setUp(self):
        self.kc = KeycloakAdminClient()

    def test_lit_groupes_et_role_dans_le_royaume(self):
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume()) as get:
            reglages = self.kc.reglages_par_defaut()
            self.kc.reglages_par_defaut()
        self.assertEqual(reglages.groupes, (("g-1", "/Grp_cicada"),))
        self.assertEqual(reglages.role, ROLE)
        self.assertEqual(get.call_count, 2, "lus une seule fois par client")

    def test_royaume_sans_groupe_par_defaut(self):
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(groupes=())):
            self.assertEqual(self.kc.reglages_par_defaut().groupes, ())

    def test_role_absent_de_la_representation_est_une_erreur(self):
        """Sans view-realm, Keycloak renvoie une représentation réduite, sans defaultRole."""
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(default_role=None)):
            with self.assertRaises(KeycloakAdminError) as ctx:
                self.kc.reglages_par_defaut()
        self.assertEqual(ctx.exception.code, "realm_defaults:default_role_unreadable")

    def test_royaume_illisible(self):
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(statut_royaume=403)):
            with self.assertRaises(KeycloakAdminError):
                self.kc.reglages_par_defaut()

    def test_groupes_par_defaut_illisibles(self):
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(statut_groupes=403)):
            with self.assertRaises(KeycloakAdminError):
                self.kc.reglages_par_defaut()


class CreationParPartialImportTests(SimpleTestCase):
    def setUp(self):
        self.kc = KeycloakAdminClient()

    def _creer(self, **kwargs):
        rapport = {"added": 1, "results": [{"id": UUID}]}
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume()), \
             mock.patch.object(KeycloakAdminClient, "_post", return_value=reponse(200, rapport)) as post:
            self.kc.create_user(
                username="jean.dupont", email="jean@example.org", first_name="Jean",
                last_name="Dupont", password="motdepasse", **kwargs,
            )
        return post

    def test_groupes_et_role_par_defaut_dans_la_charge_utile(self):
        post = self._creer(user_id=UUID)
        user = post.call_args.kwargs["json"]["users"][0]
        self.assertEqual(user["groups"], ["/Grp_cicada"])
        self.assertEqual(user["realmRoles"], ["default-roles-essai"])
        self.assertEqual(post.call_count, 1, "une seule écriture : rien à compenser")

    def test_post_users_inchange(self):
        """Keycloak pose lui-même les réglages par défaut sur ce chemin."""
        r = reponse(201)
        r.headers = {"Location": "https://kc/users/aaaa"}
        with mock.patch.object(KeycloakAdminClient, "_get") as get, \
             mock.patch.object(KeycloakAdminClient, "_post", return_value=r) as post:
            self.kc.create_user(username="j", email="j@example.org", first_name="J", last_name="D", password="x")
        get.assert_not_called()
        self.assertNotIn("realmRoles", post.call_args.kwargs["json"])

    def test_reglages_illisibles_aucun_compte_cree(self):
        with mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(default_role=None)), \
             mock.patch.object(KeycloakAdminClient, "_post") as post:
            with self.assertRaises(KeycloakAdminError):
                self.kc.create_user(
                    username="j", email="j@example.org", first_name="J", last_name="D",
                    password="x", user_id=UUID,
                )
        post.assert_not_called()


@override_settings(KEYCLOAK_SYNC_ENABLED=True)
class ValidationToutOuRienTests(BaseApiTestCase):
    def test_reglages_illisibles_annulent_la_validation(self):
        reg = make_registration(email="jean@example.org")
        actor = make_profile(is_super_admin=True)
        with mock.patch.object(comptes_existants, "compte_existant", return_value=None), \
             mock.patch.object(workflows.mirror, "create_legacy_role", return_value=NouveauRole(id_role=7, uuid_role=UUID)), \
             mock.patch.object(KeycloakAdminClient, "_get", side_effect=royaume(statut_royaume=403)), \
             mock.patch.object(KeycloakAdminClient, "_post") as post, \
             mock.patch.object(workflows.prov, "provision_user_groups_after_super_approval") as provision:
            with self.assertRaises(KeycloakAdminError):
                workflows.super_admin_approve(reg, actor.keycloak_sub)
        post.assert_not_called()
        provision.assert_not_called()
        reg.refresh_from_db()
        self.assertEqual(reg.status, RegistrationRequest.STATUS_PENDING_SUPER)
        self.assertFalse(reg.keycloak_user_id)


class FauxKeycloak:
    """Royaume de quatre comptes : complet, sans groupe, sans rôle, compte de service."""

    def __init__(self, echec_sur=()):
        self.membres = {"g-1": {"complet", "sans-role"}}
        self.porteurs = {"complet", "sans-groupe"}
        self.echec_sur = set(echec_sur)

    def reglages_par_defaut(self):
        return REGLAGES

    def list_all_group_members(self, gid):
        return [{"id": i} for i in sorted(self.membres[gid])]

    def list_role_user_ids(self, nom):
        assert nom == ROLE["name"]
        return set(self.porteurs)

    def list_all_users(self):
        return [
            {"id": "complet", "username": "complet"},
            {"id": "sans-groupe", "username": "sans.groupe", "email": "a@example.org"},
            {"id": "sans-role", "username": "sans.role"},
            {"id": "svc", "username": "service-account-inscription-admin"},
        ]

    def get_user(self, sub):
        return next(u for u in self.list_all_users() if u["id"] == sub)

    def user_join_group(self, sub, gid):
        if sub in self.echec_sur:
            raise KeycloakAdminError("user_join_group:500")
        self.membres[gid].add(sub)

    def role_composites(self, role_id):
        return [{"name": "offline_access"}, {"name": "manage-account"}]

    def add_realm_role(self, sub, role):
        assert role == ROLE
        self.porteurs.add(sub)


class RattrapageTests(SimpleTestCase):
    def _commande(self, kc, *args):
        sortie = io.StringIO()
        with override_settings(KEYCLOAK_SYNC_ENABLED=True), \
             mock.patch("inscriptions.management.commands.rattraper_reglages_par_defaut.KeycloakAdminClient", return_value=kc):
            call_command("rattraper_reglages_par_defaut", *args, stdout=sortie)
        return sortie.getvalue()

    def test_liste_les_manques_sans_compte_de_service(self):
        rapport = reglages_par_defaut.comptes_incomplets(FauxKeycloak())
        self.assertEqual(rapport.comptes_examines, 3)
        manques = {m.sub: (m.groupes, m.role) for m in rapport.manques}
        self.assertEqual(manques, {"sans-groupe": ([("g-1", "/Grp_cicada")], False), "sans-role": ([], True)})

    def test_a_blanc_n_ecrit_rien(self):
        kc = FauxKeycloak()
        sortie = self._commande(kc, "--a-blanc")
        self.assertIn("2 incomplet(s)", sortie)
        self.assertIn("sans.groupe", sortie)
        self.assertIn("manage-account", sortie)
        self.assertIn("ATTENTION", sortie)
        self.assertNotIn("sans-groupe", kc.membres["g-1"])
        self.assertNotIn("sans-role", kc.porteurs)

    def test_applique_puis_rejouable(self):
        kc = FauxKeycloak()
        self._commande(kc)
        self.assertIn("sans-groupe", kc.membres["g-1"])
        self.assertIn("sans-role", kc.porteurs)
        self.assertIn("0 incomplet(s)", self._commande(kc))

    def test_un_compte_seul(self):
        kc = FauxKeycloak()
        self._commande(kc, "--compte", "sans-role")
        self.assertIn("sans-role", kc.porteurs)
        self.assertNotIn("sans-groupe", kc.membres["g-1"])

    def test_un_echec_n_arrete_pas_les_suivants(self):
        kc = FauxKeycloak(echec_sur={"sans-groupe"})
        with self.assertRaises(CommandError):
            self._commande(kc)
        self.assertIn("sans-role", kc.porteurs)
