from django.apps import AppConfig

#: Routes publiques appelées depuis le navigateur par des applications dont on ne
#: tient pas la liste d'origines : elles ne lisent ni cookie ni jeton, et répondent
#: la même chose quelle que soit l'adresse, donc les ouvrir à toute origine ne
#: révèle rien et n'autorise rien de plus qu'un appel direct.
ROUTES_OUVERTES_A_TOUTE_ORIGINE = ("/api/login/recovery", "/api/login/recovery/")


def _origine_libre(sender, request, **kwargs):
    return request.path in ROUTES_OUVERTES_A_TOUTE_ORIGINE


class InscriptionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "inscriptions"
    verbose_name = "Inscriptions"

    def ready(self):
        from corsheaders.signals import check_request_enabled

        check_request_enabled.connect(_origine_libre, dispatch_uid="inscriptions_origine_libre")
