"""Rattrapage des réglages par défaut du royaume sur les comptes qui en manquent.

Un compte créé par ``partialImport`` — tous ceux de la plateforme depuis que l'``id``
Keycloak est l'``uuid_role`` historique — ne recevait ni les groupes par défaut ni le
rôle par défaut du royaume. Constaté le 2026-12-08 : sans « Grp_cicada », CICADA
refuse la personne. La création les pose désormais
(``KeycloakAdminClient._create_user_with_id``) ; ce module répare les comptes créés
avant.

Comparaison par ensembles plutôt que compte par compte : les membres de chaque groupe
par défaut et les porteurs du rôle par défaut se listent en quelques pages, quand
interroger chacun des ~1 200 comptes coûterait deux requêtes par compte.

Rejouable sans risque : seuls les manques sont écrits, et Keycloak ignore une
appartenance ou un rôle déjà présents.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from inscriptions.keycloak_client import KeycloakAdminClient, KeycloakAdminError, ReglagesParDefaut

logger = logging.getLogger("inscriptions.reglages_par_defaut")


@dataclass
class Manque:
    sub: str
    username: str
    email: str
    groupes: list[tuple[str, str]] = field(default_factory=list)
    role: bool = False


@dataclass
class Rapport:
    reglages: ReglagesParDefaut
    comptes_examines: int = 0
    manques: list[Manque] = field(default_factory=list)
    corriges: list[str] = field(default_factory=list)
    erreurs: list[tuple[str, str]] = field(default_factory=list)


def _est_compte_de_service(user: dict) -> bool:
    # GET /users les exclut déjà ; garde au cas où une version les renverrait.
    return bool(user.get("serviceAccountClientLink")) or str(user.get("username", "")).startswith("service-account-")


def comptes_incomplets(kc: KeycloakAdminClient, *, sub: str | None = None) -> Rapport:
    """Liste les comptes du royaume auxquels manque un groupe ou le rôle par défaut."""
    reglages = kc.reglages_par_defaut()
    rapport = Rapport(reglages=reglages)
    membres = {gid: {m["id"] for m in kc.list_all_group_members(gid) if m.get("id")} for gid, _ in reglages.groupes}
    porteurs = kc.list_role_user_ids(reglages.role["name"])
    users = [kc.get_user(sub)] if sub else kc.list_all_users()
    for user in users:
        uid = user.get("id")
        if not uid or _est_compte_de_service(user):
            continue
        rapport.comptes_examines += 1
        manque = Manque(
            sub=uid,
            username=user.get("username", ""),
            email=user.get("email", ""),
            groupes=[(gid, chemin) for gid, chemin in reglages.groupes if uid not in membres[gid]],
            role=uid not in porteurs,
        )
        if manque.groupes or manque.role:
            rapport.manques.append(manque)
    return rapport


def appliquer(kc: KeycloakAdminClient, rapport: Rapport) -> Rapport:
    """Pose les réglages manquants. Un compte en échec n'arrête pas les suivants."""
    for manque in rapport.manques:
        try:
            for gid, _ in manque.groupes:
                kc.user_join_group(manque.sub, gid)
            if manque.role:
                kc.add_realm_role(manque.sub, rapport.reglages.role)
        except KeycloakAdminError as exc:
            logger.error("Réglages par défaut non posés sur %s : %s", manque.sub, exc.code)
            rapport.erreurs.append((manque.sub, exc.code))
        else:
            rapport.corriges.append(manque.sub)
    return rapport
