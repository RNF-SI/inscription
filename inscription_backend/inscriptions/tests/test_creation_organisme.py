"""Création d'un organisme absent du référentiel par un super-admin."""

from unittest import mock

from django.test import override_settings
from rest_framework import status

from inscriptions.models import AuditLog, Organisme
from inscriptions.services import creation_organisme as svc
from inscriptions.services.legacy_writer import LegacyWriteError, NouvelOrganisme
from inscriptions.tests.helpers import BaseApiTestCase, auth_client, make_profile

URL = "/api/admin/organismes/"


class FauxLegacy:
    """``bib_organismes`` bouchonnée : lignes existantes par nom, séquence à partir de 900."""

    def __init__(self, existants=None, actif=True):
        self.existants = {k.casefold(): v for k, v in (existants or {}).items()}
        self.actif = actif
        self.crees = []

    def is_enabled(self):
        return self.actif

    def find_organisme(self, *, uuid_organisme="", nom_organisme=""):
        return self.existants.get(" ".join(nom_organisme.split()).casefold())

    def create_organisme(self, *, nom_organisme, **_):
        nouveau = NouvelOrganisme(900 + len(self.crees), f"uuid-{len(self.crees)}")
        self.crees.append(nom_organisme)
        return nouveau


class ServiceTests(BaseApiTestCase):
    def _creer(self, nom, legacy):
        with mock.patch.object(svc, "legacy_writer", legacy), \
             mock.patch.object(svc.mirror.legacy_writer, "is_enabled", return_value=False):
            return svc.creer_organisme(nom, "actor")

    def test_cree_dans_bib_organismes_puis_ici(self):
        legacy = FauxLegacy()
        r = self._creer("  Syndicat   des Test ", legacy)
        self.assertEqual(r.statut, svc.STATUT_CREE)
        self.assertEqual(legacy.crees, ["Syndicat des Test"])
        org = Organisme.objects.get(pk=900)
        self.assertEqual(org.nom_organisme, "Syndicat des Test")
        self.assertEqual(org.uuid_organisme, "uuid-0")
        self.assertEqual(org.keycloak_slug, "syndicat-des-test")
        self.assertTrue(AuditLog.objects.filter(action="organisme_cree").exists())

    def test_nom_deja_au_referentiel_renvoie_l_existant(self):
        Organisme.objects.create(id_organisme=5, nom_organisme="Syndicat des test ", keycloak_slug="s")
        legacy = FauxLegacy()
        r = self._creer("SYNDICAT DES TEST", legacy)
        self.assertEqual((r.statut, r.organisme.pk), (svc.STATUT_EXISTANT, 5))
        self.assertEqual(legacy.crees, [])

    def test_ligne_historique_existante_adoptee(self):
        legacy = FauxLegacy(existants={"Mairie de Test": NouvelOrganisme(77, "uuid-77")})
        r = self._creer("mairie de test", legacy)
        self.assertEqual((r.statut, r.organisme.pk), (svc.STATUT_ADOPTE, 77))
        self.assertEqual(legacy.crees, [])

    def test_slug_deja_pris_suffixe(self):
        Organisme.objects.create(id_organisme=1, nom_organisme="Syndicat des Tests", keycloak_slug="syndicat-des-test")
        r = self._creer("Syndicat des Test!", FauxLegacy())
        self.assertEqual(r.organisme.keycloak_slug, "syndicat-des-test-900")

    def test_slug_pris_dans_keycloak_par_un_autre_organisme(self):
        kc = mock.MagicMock()
        kc.find_group_by_path.return_value = {"id": "g"}
        kc.get_group.return_value = {"attributes": {"id_organisme": ["12"]}}
        with override_settings(KEYCLOAK_SYNC_ENABLED=True), \
             mock.patch.object(svc, "KeycloakAdminClient", return_value=kc):
            r = self._creer("Syndicat des Test", FauxLegacy())
        self.assertEqual(r.organisme.keycloak_slug, "syndicat-des-test-900")

    def test_sans_base_historique_refuse(self):
        with self.assertRaises(svc.CreationImpossible):
            self._creer("Syndicat des Test", FauxLegacy(actif=False))
        self.assertFalse(Organisme.objects.exists())

    def test_nom_trop_court(self):
        with self.assertRaises(svc.CreationImpossible):
            self._creer(" ab ", FauxLegacy())


class RouteTests(BaseApiTestCase):
    def test_reservee_aux_super_admins(self):
        auth_client(self.client, make_profile())
        r = self.client.post(URL, {"nom_organisme": "Syndicat des Test"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)

    def test_creation_201(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        org = Organisme(id_organisme=900, nom_organisme="Syndicat des Test")
        with mock.patch.object(svc, "creer_organisme", return_value=svc.Resultat(org, svc.STATUT_CREE)):
            r = self.client.post(URL, {"nom_organisme": "Syndicat des Test"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.json(), {"organisme": {"id_organisme": 900, "nom_organisme": "Syndicat des Test"}, "statut": "cree"})

    def test_existant_200(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        org = Organisme(id_organisme=5, nom_organisme="Syndicat des Test")
        with mock.patch.object(svc, "creer_organisme", return_value=svc.Resultat(org, svc.STATUT_EXISTANT)):
            r = self.client.post(URL, {"nom_organisme": "syndicat des test"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)

    def test_refus_400_et_echec_502(self):
        auth_client(self.client, make_profile(is_super_admin=True))
        with mock.patch.object(svc, "creer_organisme", side_effect=svc.CreationImpossible("non")):
            r = self.client.post(URL, {"nom_organisme": "x"}, format="json")
        self.assertEqual((r.status_code, r.json()["detail"]), (400, "non"))
        with mock.patch.object(svc, "creer_organisme", side_effect=LegacyWriteError("boom")):
            r = self.client.post(URL, {"nom_organisme": "Syndicat"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_502_BAD_GATEWAY)
