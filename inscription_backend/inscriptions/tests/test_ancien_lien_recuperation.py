"""``POST /api/login/recovery`` : l'ancien lien « Mot de passe oublié » des applications.

Le module ``home-rnf`` figé dans les anciennes applications appelle cette adresse,
servie autrefois par le backend Flask. Elle doit déclencher le parcours actuel, garder
l'ancien format de réponse et accepter un appel venu de n'importe quelle origine.
"""

from unittest.mock import patch

from django.core.cache import cache

from inscriptions.tests.helpers import BaseApiTestCase

ORIGINE = "https://valeurs-ajoutees.reserves-naturelles.org"


class AncienLienRecuperationTests(BaseApiTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)

    def test_declenche_le_parcours_actuel(self):
        with patch("inscriptions.views.password_reset_svc.request_reset") as demande:
            r = self.client.post("/api/login/recovery", {"email": "karine@example.org"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("msg", r.json())
        demande.assert_called_once_with("karine@example.org")

    def test_accepte_aussi_la_barre_finale(self):
        with patch("inscriptions.views.password_reset_svc.request_reset") as demande:
            r = self.client.post("/api/login/recovery/", {"email": "karine@example.org"}, format="json")
        self.assertEqual(r.status_code, 200)
        demande.assert_called_once()

    def test_adresse_invalide_renvoie_msg(self):
        with patch("inscriptions.views.password_reset_svc.request_reset") as demande:
            r = self.client.post("/api/login/recovery", {"email": "pas-une-adresse"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json(), {"msg": "Adresse e-mail invalide."})
        demande.assert_not_called()

    def test_limite_de_debit_renvoie_msg(self):
        from rest_framework.throttling import SimpleRateThrottle

        with patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"password_reset": "1/hour"}), patch(
            "inscriptions.views.password_reset_svc.request_reset"
        ):
            self.client.post("/api/login/recovery", {"email": "a@example.org"}, format="json")
            r = self.client.post("/api/login/recovery", {"email": "a@example.org"}, format="json")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(list(r.json()), ["msg"])

    def test_ouverte_a_toute_origine(self):
        r = self.client.options(
            "/api/login/recovery",
            HTTP_ORIGIN=ORIGINE,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), ORIGINE)

    def test_les_autres_routes_gardent_leur_liste_d_origines(self):
        r = self.client.options(
            "/api/password-reset/",
            HTTP_ORIGIN=ORIGINE,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )
        self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
