"""Ajoute aux groupes par défaut et au rôle par défaut du royaume les comptes qui en manquent.

Les comptes créés par ``partialImport`` (inscriptions validées, import de l'existant)
ne les recevaient pas : sans « Grp_cicada », CICADA les refuse. La création les pose
désormais ; cette commande répare les comptes créés avant.

    python manage.py rattraper_reglages_par_defaut --a-blanc     # liste, n'écrit rien
    python manage.py rattraper_reglages_par_defaut --compte <sub> # un seul compte
    python manage.py rattraper_reglages_par_defaut

Groupes et rôle sont lus dans le royaume, rien n'est écrit en dur. Rejouable sans
risque : seuls les manques sont écrits.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from inscriptions.keycloak_client import KeycloakAdminClient, KeycloakAdminError
from inscriptions.services import reglages_par_defaut


class Command(BaseCommand):
    help = "Ajoute aux groupes et au rôle par défaut du royaume les comptes qui en manquent."

    def add_arguments(self, parser):
        parser.add_argument("--a-blanc", action="store_true", dest="a_blanc", help="Liste les comptes sans rien écrire.")
        parser.add_argument("--compte", dest="sub", default="", help="Limite au compte de cet identifiant Keycloak.")

    def handle(self, *args, **options):
        if not settings.KEYCLOAK_SYNC_ENABLED:
            raise CommandError("KEYCLOAK_SYNC_ENABLED est désactivé.")
        a_blanc = options["a_blanc"]
        kc = KeycloakAdminClient()
        try:
            rapport = reglages_par_defaut.comptes_incomplets(kc, sub=options["sub"] or None)
        except KeycloakAdminError as exc:
            raise CommandError(f"Keycloak : {exc.code} — {exc.detail}")

        ecrire = self.stdout.write
        if a_blanc:
            ecrire(self.style.WARNING("--- à blanc : rien n'a été écrit ---"))
        ecrire(f"Royaume {settings.KEYCLOAK_REALM}")
        ecrire(f"  groupes par défaut : {', '.join(rapport.reglages.chemins_groupes) or '(aucun)'}")
        ecrire(f"  rôle par défaut    : {rapport.reglages.role['name']}")
        try:
            confere = [c.get("name", "") for c in kc.role_composites(rapport.reglages.role["id"])]
        except KeycloakAdminError as exc:
            confere = [f"(illisible : {exc.code})"]
        ecrire(f"  qui confère        : {', '.join(confere) or '(rien)'}")
        if "manage-account" in confere:
            # Le mot de passe se change par la plateforme seulement : la console de
            # compte n'écrit que dans Keycloak, pas dans t_roles (voir CLAUDE.md).
            ecrire(self.style.WARNING(
                "  ATTENTION : le rôle par défaut confère manage-account. Les comptes qui le "
                "reçoivent pourront changer leur mot de passe dans la console de compte "
                "Keycloak, sans que t_roles suive."
            ))
        ecrire(f"{rapport.comptes_examines} compte(s) examiné(s), {len(rapport.manques)} incomplet(s)")
        for m in rapport.manques:
            manques = [chemin for _, chemin in m.groupes] + ([rapport.reglages.role["name"]] if m.role else [])
            ecrire(f"  {m.sub}  {m.username:30} {m.email:40} manque : {', '.join(manques)}")

        if a_blanc or not rapport.manques:
            return
        reglages_par_defaut.appliquer(kc, rapport)
        ecrire(self.style.SUCCESS(f"{len(rapport.corriges)} compte(s) corrigé(s)"))
        if rapport.erreurs:
            for sub, code in rapport.erreurs:
                ecrire(self.style.ERROR(f"  échec {sub} : {code}"))
            raise CommandError(f"{len(rapport.erreurs)} compte(s) en échec — relancer la commande après correction.")
