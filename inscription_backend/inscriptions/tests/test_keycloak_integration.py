"""
Tests d'intégration Keycloak — realm dédié dans .env (ex. inscription-test).

  # .env local : KEYCLOAK_REALM=inscription-test + secrets du realm de test
  export KEYCLOAK_TEST_INTEGRATION=1
  DJANGO_SETTINGS_MODULE=config.settings python manage.py test inscriptions.tests.test_keycloak_integration
"""

import uuid
from unittest import skipUnless, SkipTest

from django.conf import settings
from django.test import TestCase

from inscriptions.keycloak_client import KeycloakAdminClient, KeycloakAdminError
from inscriptions.tests.helpers import keycloak_integration_enabled

_FORBIDDEN_REALMS = {"rnf", "si-rnf", "master", "production", "prod"}


def _safe_realm() -> bool:
    if not keycloak_integration_enabled():
        return False
    realm = (settings.KEYCLOAK_REALM or "").strip().lower()
    if realm in _FORBIDDEN_REALMS:
        return False
    return bool(realm)


@skipUnless(_safe_realm(), "KEYCLOAK_TEST_INTEGRATION=1 et KEYCLOAK_REALM hors prod requis")
class KeycloakIntegrationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        kc = KeycloakAdminClient()
        try:
            kc.list_top_groups()
        except KeycloakAdminError as exc:
            if "403" in str(exc):
                raise SkipTest(
                    "inscription-admin : compte de service sans rôles realm-management "
                    "(view-groups, manage-groups, view-users, manage-users). "
                    "Keycloak → Clients → inscription-admin → Service account roles."
                ) from exc
            raise

    def setUp(self):
        self.kc = KeycloakAdminClient()

    def test_ensure_application_group(self):
        slug = f"test-app-{uuid.uuid4().hex[:8]}"
        group_id = self.kc.ensure_application_group(slug)
        self.assertTrue(group_id)
        group_id_2 = self.kc.ensure_application_group(slug)
        self.assertEqual(group_id_2, group_id)

    def test_create_user_and_join_application_group(self):
        slug = f"test-app-{uuid.uuid4().hex[:8]}"
        group_id = self.kc.ensure_application_group(slug)
        username = f"testuser-{uuid.uuid4().hex[:8]}"
        email = f"{username}@test.local"

        user_id = self.kc.create_user(
            username=username,
            email=email,
            first_name="Test",
            last_name="Integration",
            password="TestPass123!",
            temporary_password=False,
            require_verify_email=False,
        )
        self.kc.user_join_group(user_id, group_id)
        groups = self.kc.get_user_groups(user_id)
        paths = {g.get("path", "") for g in groups}
        self.assertTrue(any(slug in p for p in paths), msg=f"paths={paths}")


@skipUnless(_safe_realm(), "KEYCLOAK_TEST_INTEGRATION=1 et KEYCLOAK_REALM hors prod requis")
class ReglagesParDefautIntegrationTests(TestCase):
    """Un compte créé par ``partialImport`` doit recevoir groupes et rôle par défaut.

    Constaté en production le 2026-12-08 : sans « Grp_cicada », groupe par défaut,
    CICADA refusait les comptes créés par la plateforme. Le test pose un groupe par
    défaut temporaire (il faut ``manage-realm`` au compte de service), compare les
    trois chemins de création, puis remet le royaume en l'état.
    """

    def setUp(self):
        import requests

        self.kc = KeycloakAdminClient()
        self.h = uuid.uuid4().hex[:8]
        r = self.kc._post("/groups", json={"name": f"essai-defaut-{self.h}"})
        self.assertEqual(r.status_code, 201, r.text)
        self.gid = r.headers["Location"].rstrip("/").split("/")[-1]
        self.addCleanup(self.kc._delete, f"/groups/{self.gid}")
        r = self.kc._request(requests.put, f"/default-groups/{self.gid}")
        if r.status_code == 403:
            raise SkipTest("manage-realm requis pour poser un groupe par défaut temporaire")
        self.assertIn(r.status_code, (200, 204), r.text)
        self.addCleanup(self.kc._delete, f"/default-groups/{self.gid}")
        self.chemin = f"/essai-defaut-{self.h}"
        self.role = self.kc.reglages_par_defaut().role["name"]

    def _etat(self, uid):
        groupes = {g["path"] for g in self.kc.get_user_groups(uid)}
        roles = {r["name"] for r in self.kc._get(f"/users/{uid}/role-mappings/realm").json()}
        return self.chemin in groupes, self.role in roles

    def _creer(self, nom, **kwargs):
        uid = self.kc.create_user(
            username=f"{nom}-{self.h}", email=f"{nom}-{self.h}@example.org",
            first_name="Essai", last_name="Défaut", password="Essai-2026-defaut!", **kwargs,
        )
        self.addCleanup(self.kc.delete_user, uid)
        return uid

    def _partial_import_brut(self, nom):
        """Le chemin d'avant la correction : partialImport sans réglages."""
        uid = str(uuid.uuid4())
        r = self.kc._post("/partialImport", json={"ifResourceExists": "FAIL", "users": [{
            "id": uid, "username": f"{nom}-{self.h}", "email": f"{nom}-{self.h}@example.org", "enabled": True,
        }]})
        self.assertEqual(r.status_code, 200, r.text)
        self.addCleanup(self.kc.delete_user, uid)
        return uid

    def test_post_users_pose_les_reglages_et_partialimport_brut_non(self):
        self.assertEqual(self._etat(self._creer("essai-post")), (True, True))
        self.assertEqual(self._etat(self._partial_import_brut("essai-brut")), (False, False))

    def test_creation_avec_id_impose_recoit_les_reglages(self):
        uid = self._creer("essai-id", user_id=str(uuid.uuid4()))
        self.assertEqual(self._etat(uid), (True, True))

    def test_rattrapage_d_un_compte_incomplet(self):
        from inscriptions.services import reglages_par_defaut

        uid = self._partial_import_brut("essai-rattrapage")
        rapport = reglages_par_defaut.comptes_incomplets(self.kc, sub=uid)
        self.assertEqual(len(rapport.manques), 1)
        reglages_par_defaut.appliquer(self.kc, rapport)
        self.assertEqual(self._etat(uid), (True, True))
        self.assertEqual(reglages_par_defaut.comptes_incomplets(self.kc, sub=uid).manques, [])
