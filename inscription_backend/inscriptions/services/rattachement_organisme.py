"""Rattachement après coup d'un compte existant à un organisme du référentiel.

Rattrape les comptes créés sans organisme — en particulier ceux dont l'inscription
portait un nom tapé hors liste, perdu avant que la demande ne le garde. Sans groupe
``/organismes/<slug>``, les applications qui lisent l'organisme dans Keycloak
(CICADA notamment) traitent le compte comme n'appartenant à aucune structure.

Un compte n'a qu'un organisme : ``t_roles.id_organisme`` est une colonne simple, et
``first_organisme_group_path`` prendrait arbitrairement le premier de plusieurs
groupes. Rattacher à un organisme retire donc des autres.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from django.conf import settings

from inscriptions.keycloak_client import KeycloakAdminClient
from inscriptions.models import AuditLog, Organisme
from inscriptions.services import mirror
from inscriptions.services.provisioning import organisme_slug

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OrganismeDuCompte:
    """Organisme lu dans les groupes Keycloak d'un compte."""

    chemin: str
    organisme: Organisme | None

    @property
    def nom(self) -> str:
        if self.organisme is not None:
            return self.organisme.nom_organisme
        return self.chemin.rsplit("/", 1)[-1]


def _racine() -> str:
    return (getattr(settings, "KEYCLOAK_GROUP_ORGANISMES", "organismes") or "organismes").strip("/")


def groupes_organisme(groups: list[dict]) -> list[dict]:
    """Groupes ``/organismes/<slug>`` parmi ceux d'un compte (sous-groupes exclus)."""
    prefix = f"/{_racine()}/"
    out = []
    for group in groups or []:
        path = "/" + str(group.get("path") or "").strip().strip("/")
        if not path.startswith(prefix):
            continue
        if "/" in path[len(prefix):]:
            continue
        out.append(group)
    return out


def _organisme_pour_groupe(kc: KeycloakAdminClient, group: dict) -> Organisme | None:
    path = "/" + str(group.get("path") or "").strip("/")
    slug = path.rsplit("/", 1)[-1]
    org = Organisme.objects.filter(keycloak_slug=slug).first()
    if org:
        return org
    # Organisme sans keycloak_slug : son groupe porte le slug dérivé du nom, et
    # l'id_organisme en attribut. La représentation renvoyée par /users/{id}/groups
    # n'a pas les attributs, d'où la relecture du groupe.
    attrs = group.get("attributes")
    if attrs is None and group.get("id"):
        attrs = (kc.get_group(group["id"]) or {}).get("attributes")
    ids = (attrs or {}).get("id_organisme") or []
    try:
        id_organisme = int(str(ids[0]).strip()) if ids else None
    except (TypeError, ValueError):
        id_organisme = None
    if id_organisme is not None:
        return Organisme.objects.filter(pk=id_organisme).first()
    return None


def organisme_du_compte(kc: KeycloakAdminClient, groups: list[dict]) -> OrganismeDuCompte | None:
    """Organisme actuel d'un compte, ``None`` s'il n'en a pas."""
    candidats = groupes_organisme(groups)
    if not candidats:
        return None
    group = sorted(candidats, key=lambda g: str(g.get("path") or ""))[0]
    return OrganismeDuCompte(
        chemin="/" + str(group.get("path") or "").strip("/"),
        organisme=_organisme_pour_groupe(kc, group),
    )


def rattacher(kc: KeycloakAdminClient, user_sub: str, organisme: Organisme, actor_sub: str) -> None:
    """Rattache ``user_sub`` à ``organisme``, dans la base historique et dans Keycloak.

    Même ordre que partout ailleurs : l'écriture historique d'abord, parce qu'elle
    s'annule ; chaque mouvement de groupe Keycloak empile son inverse.
    """
    groups = kc.get_user_groups(user_sub)
    actuels = groupes_organisme(groups)

    with mirror.atomic_mirror() as undo:
        mirror.legacy_set_organisme(kc, user_sub, organisme.id_organisme)

        gid = kc.ensure_organisme_group(
            organisme_slug(organisme),
            organisme.id_organisme,
            organisme.nom_organisme,
            organisme.uuid_organisme or "",
        )
        deja_membre = any(g.get("id") == gid for g in actuels)
        if not deja_membre:
            kc.user_join_group(user_sub, gid)
            undo.push(lambda: kc.user_leave_group(user_sub, gid))

        for group in actuels:
            ancien = group.get("id")
            if not ancien or ancien == gid:
                continue
            kc.user_leave_group(user_sub, ancien)
            undo.push(lambda ancien=ancien: kc.user_join_group(user_sub, ancien))

        AuditLog.objects.create(
            actor_sub=actor_sub or "",
            action="admin_user_organisme",
            payload={
                "user_sub": user_sub,
                "id_organisme": organisme.id_organisme,
                "anciens_groupes": [str(g.get("path") or "") for g in actuels],
            },
        )
