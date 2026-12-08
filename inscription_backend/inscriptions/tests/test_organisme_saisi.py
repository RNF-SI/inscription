"""Organisme tapé hors liste à l'inscription (issue #43).

Le nom saisi par « Ajouter votre organisme » était accepté puis perdu : ni la demande,
ni les courriels, ni la liste du super-admin ne le gardaient, et le compte naissait
sans groupe ``/organismes/<slug>``. Ces tests couvrent les trois volets de la
correction : garder le nom, choisir l'organisme à la validation, rattacher après coup.
"""

from unittest import mock

from django.core import mail
from django.test import override_settings
from rest_framework import status

from inscriptions.keycloak_client import KeycloakAdminError
from inscriptions.models import AuditLog, Organisme, RegistrationRequest
from inscriptions.services import mirror, rattachement_organisme, workflows
from inscriptions.tests.helpers import (
    BaseApiTestCase,
    auth_client,
    make_profile,
    make_registration,
    signup_payload,
)

NOM = "Communauté de communes du Test"


def _approve_url(reg) -> str:
    return f"/api/admin/registration-requests/{reg.public_id}/super-approve/"


class NomSaisiConserveTests(BaseApiTestCase):
    def test_le_nom_saisi_est_garde_sur_la_demande(self):
        r = self.client.post(
            "/api/register/", signup_payload(organisme=f"  {NOM}  ", id_organisme=""), format="json"
        )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        reg = RegistrationRequest.objects.get()
        self.assertIsNone(reg.organisme)
        self.assertEqual(reg.organisme_saisi, NOM)

    def test_le_nom_saisi_figure_dans_les_deux_courriels(self):
        self.client.post("/api/register/", signup_payload(organisme=NOM, id_organisme=""), format="json")
        self.assertTrue(mail.outbox)
        for message in mail.outbox:
            self.assertIn(f"{NOM} (hors liste)", message.body)

    def test_un_organisme_choisi_dans_la_liste_l_emporte(self):
        org = Organisme.objects.create(id_organisme=12, nom_organisme="RNF")
        self.client.post(
            "/api/register/", signup_payload(organisme=NOM, id_organisme=org.pk), format="json"
        )
        reg = RegistrationRequest.objects.get()
        self.assertEqual(reg.organisme, org)
        self.assertEqual(reg.organisme_saisi, "")

    def test_le_super_admin_voit_le_nom_saisi(self):
        make_registration(organisme_saisi=NOM)
        auth_client(self.client, make_profile(is_super_admin=True))
        ligne = self.client.get("/api/admin/registration-requests/").json()[0]
        self.assertEqual(ligne["organisme_saisi"], NOM)
        self.assertEqual(ligne["organisme"], "")
        self.assertIsNone(ligne["id_organisme"])


class ChoixALaValidationTests(BaseApiTestCase):
    def setUp(self):
        super().setUp()
        self.org = Organisme.objects.create(id_organisme=42, nom_organisme=NOM)
        auth_client(self.client, make_profile(is_super_admin=True))

    def test_sans_organisme_la_validation_demande_un_choix(self):
        reg = make_registration(organisme_saisi=NOM)
        r = self.client.post(_approve_url(reg), {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(r.json()["code"], "organisme_requis")
        self.assertEqual(r.json()["organisme_saisi"], NOM)
        reg.refresh_from_db()
        self.assertEqual(reg.status, RegistrationRequest.STATUS_PENDING_SUPER)

    def test_l_organisme_choisi_part_dans_la_base_historique(self):
        reg = make_registration(organisme_saisi=NOM)
        vus = []
        with mock.patch.object(
            mirror, "create_legacy_role", side_effect=lambda registration, pw: vus.append(registration.organisme)
        ):
            r = self.client.post(_approve_url(reg), {"id_organisme": self.org.pk}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(vus, [self.org])
        reg.refresh_from_db()
        self.assertEqual(reg.organisme, self.org)
        self.assertEqual(reg.organisme_saisi, NOM)
        trace = AuditLog.objects.get(action="super_admin_approve")
        self.assertEqual(trace.payload["organisme_demande"], f"{NOM} (hors liste)")
        self.assertEqual(trace.payload["id_organisme"], self.org.pk)

    def test_l_organisme_choisi_part_dans_keycloak(self):
        reg = make_registration(organisme_saisi=NOM)
        kc = mock.MagicMock()
        kc.create_user.return_value = "kc-sub"
        kc.ensure_organisme_group.return_value = "gid-org"
        with override_settings(KEYCLOAK_SYNC_ENABLED=True), \
             mock.patch.object(workflows, "KeycloakAdminClient", return_value=kc), \
             mock.patch.object(workflows.comptes_existants, "compte_existant", return_value=None), \
             mock.patch.object(workflows, "_registration_user_info", return_value=mock.MagicMock()), \
             mock.patch.object(workflows, "list_application_admins", return_value=[]), \
             mock.patch.object(workflows, "list_application_admin_subs", return_value=[]):
            workflows.super_admin_approve(reg, "actor", organisme=self.org)
        args = kc.ensure_organisme_group.call_args.args
        self.assertEqual(args[1:3], (self.org.pk, NOM))
        kc.user_join_group.assert_any_call("kc-sub", "gid-org")

    def test_organisme_choisi_dans_la_liste_a_l_inscription(self):
        """Parcours habituel : organisme trouvé dans la liste, validé sans autre choix."""
        org = Organisme.objects.create(
            id_organisme=12, nom_organisme="Réserves Naturelles de France", uuid_organisme="uuid-rnf"
        )
        self.client.post("/api/register/", signup_payload(id_organisme=org.pk, organisme=""), format="json")
        reg = RegistrationRequest.objects.get()
        self.assertEqual(reg.organisme, org)

        kc = mock.MagicMock()
        kc.create_user.return_value = "kc-sub"
        kc.ensure_organisme_group.return_value = "gid-rnf"
        with override_settings(KEYCLOAK_SYNC_ENABLED=True), \
             mock.patch.object(workflows, "KeycloakAdminClient", return_value=kc), \
             mock.patch.object(workflows.comptes_existants, "compte_existant", return_value=None), \
             mock.patch.object(workflows, "_registration_user_info", return_value=mock.MagicMock()), \
             mock.patch.object(workflows, "list_application_admins", return_value=[]), \
             mock.patch.object(workflows, "list_application_admin_subs", return_value=[]):
            r = self.client.post(_approve_url(reg))
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        kc.ensure_organisme_group.assert_called_once_with(
            "reserves-naturelles-de-france", 12, "Réserves Naturelles de France", "uuid-rnf"
        )
        kc.user_join_group.assert_called_once_with("kc-sub", "gid-rnf")

    def test_valider_sans_organisme_en_connaissance_de_cause(self):
        reg = make_registration(organisme_saisi=NOM)
        r = self.client.post(_approve_url(reg), {"sans_organisme": True}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        reg.refresh_from_db()
        self.assertIsNone(reg.organisme)

    def test_organisme_inconnu_refuse(self):
        reg = make_registration(organisme_saisi=NOM)
        r = self.client.post(_approve_url(reg), {"id_organisme": 9999}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        reg.refresh_from_db()
        self.assertEqual(reg.status, RegistrationRequest.STATUS_PENDING_SUPER)

    def test_demande_deja_rattachee_validee_sans_corps(self):
        reg = make_registration(organisme=self.org)
        r = self.client.post(_approve_url(reg))
        self.assertEqual(r.status_code, status.HTTP_200_OK)


def _kc_avec_groupes(groupes):
    kc = mock.MagicMock()
    kc.get_user_groups.return_value = groupes
    kc.ensure_organisme_group.return_value = "gid-nouveau"
    return kc


class RattachementServiceTests(BaseApiTestCase):
    def setUp(self):
        super().setUp()
        self.org = Organisme.objects.create(id_organisme=7, nom_organisme="CEN Normandie", keycloak_slug="cen-normandie")

    def test_rattache_et_quitte_l_ancien_organisme(self):
        kc = _kc_avec_groupes(
            [
                {"id": "gid-ancien", "path": "/organismes/ancien"},
                {"id": "gid-rn", "path": "/reserves/RNN41"},
            ]
        )
        with mock.patch.object(mirror, "legacy_set_organisme") as legacy:
            rattachement_organisme.rattacher(kc, "sub-1", self.org, "actor")
        legacy.assert_called_once_with(kc, "sub-1", 7)
        kc.ensure_organisme_group.assert_called_once_with("cen-normandie", 7, "CEN Normandie", "")
        kc.user_join_group.assert_called_once_with("sub-1", "gid-nouveau")
        kc.user_leave_group.assert_called_once_with("sub-1", "gid-ancien")
        self.assertTrue(AuditLog.objects.filter(action="admin_user_organisme").exists())

    def test_deja_membre_ne_rejoint_pas_deux_fois(self):
        kc = _kc_avec_groupes([{"id": "gid-nouveau", "path": "/organismes/cen-normandie"}])
        with mock.patch.object(mirror, "legacy_set_organisme"):
            rattachement_organisme.rattacher(kc, "sub-1", self.org, "actor")
        kc.user_join_group.assert_not_called()
        kc.user_leave_group.assert_not_called()

    def test_echec_keycloak_defait_le_rattachement(self):
        kc = _kc_avec_groupes([{"id": "gid-ancien", "path": "/organismes/ancien"}])
        kc.user_leave_group.side_effect = KeycloakAdminError("boom")
        with mock.patch.object(mirror, "legacy_set_organisme"):
            with self.assertRaises(KeycloakAdminError):
                rattachement_organisme.rattacher(kc, "sub-1", self.org, "actor")
        # Le groupe rejoint est quitté par la compensation, et aucune trace n'est écrite.
        self.assertIn(mock.call("sub-1", "gid-nouveau"), kc.user_leave_group.call_args_list)
        self.assertFalse(AuditLog.objects.filter(action="admin_user_organisme").exists())

    def test_organisme_du_compte_par_slug_puis_par_attribut(self):
        kc = mock.MagicMock()
        lu = rattachement_organisme.organisme_du_compte(kc, [{"id": "g", "path": "/organismes/cen-normandie"}])
        self.assertEqual(lu.organisme, self.org)

        kc.get_group.return_value = {"attributes": {"id_organisme": ["7"]}}
        lu = rattachement_organisme.organisme_du_compte(kc, [{"id": "g", "path": "/organismes/autre-slug"}])
        self.assertEqual(lu.organisme, self.org)

        self.assertIsNone(rattachement_organisme.organisme_du_compte(kc, [{"path": "/reserves/RNN41"}]))


@override_settings(KEYCLOAK_SYNC_ENABLED=True)
class RattachementApiTests(BaseApiTestCase):
    def setUp(self):
        super().setUp()
        self.org = Organisme.objects.create(id_organisme=7, nom_organisme="CEN Normandie", keycloak_slug="cen-normandie")
        self.url = "/api/admin/users/sub-1/organisme/"

    def test_reserve_aux_super_admins(self):
        auth_client(self.client, make_profile())
        r = self.client.put(self.url, {"id_organisme": 7}, format="json")
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)

    def test_rattache(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        with mock.patch("inscriptions.views.KeycloakAdminClient") as kc_cls, \
             mock.patch.object(rattachement_organisme, "rattacher") as rattacher:
            r = self.client.put(self.url, {"id_organisme": 7}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.json()["organisme"]["nom_organisme"], "CEN Normandie")
        rattacher.assert_called_once()
        self.assertEqual(rattacher.call_args.args[1:3], ("sub-1", self.org))

    def test_organisme_requis(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        r = self.client.put(self.url, {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_echec_keycloak_502(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        with mock.patch("inscriptions.views.KeycloakAdminClient"), \
             mock.patch.object(rattachement_organisme, "rattacher", side_effect=KeycloakAdminError("x")):
            r = self.client.put(self.url, {"id_organisme": 7}, format="json")
        self.assertEqual(r.status_code, status.HTTP_502_BAD_GATEWAY)

    def test_acces_utilisateur_expose_l_organisme(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        with mock.patch("inscriptions.views.KeycloakAdminClient") as kc_cls:
            kc = kc_cls.return_value
            kc.get_user.return_value = {"email": "x@test.local", "username": "x"}
            kc.get_user_groups.return_value = [{"id": "g", "path": "/organismes/cen-normandie"}]
            r = self.client.get("/api/admin/users/sub-1/application-access/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.json()["organisme"], {"id_organisme": 7, "nom_organisme": "CEN Normandie"})
