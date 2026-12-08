"""Création d'un organisme absent du référentiel, par un super-admin.

Reprend l'étape que l'équipe SI faisait à la main dans UsersHub : l'ancien courriel
d'inscription demandait de « vérifier si l'OG est bien absent de notre base, et le
rajouter le cas échéant ». UsersHub n'étant plus utilisé, c'est ici qu'elle se fait.

L'ordre est celui de la synchronisation RADIS (``radis._creer_organisme``) et pour la
même raison : ``Organisme.id_organisme`` **est** la clé primaire de
``utilisateurs.bib_organismes``, que ``t_roles.id_organisme`` référence. La ligne
historique d'abord, la séquence donne l'identifiant, la ligne locale le reprend.

Aucun groupe Keycloak n'est créé ici : il le sera par ``ensure_organisme_group`` au
premier compte rattaché, comme pour tout organisme. Un groupe sans membre n'apporte
rien et la règle vaut pour les autres organismes.

Les organismes qui gèrent une réserve ne devraient pas passer par ici : RADIS en est
la source, et la synchronisation les apporte. Rien ne l'empêche techniquement — un
organisme créé ici serait adopté par RADIS plus tard, sur son nom — mais l'écran le
rappelle.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from django.conf import settings
from django.utils.text import slugify

from inscriptions.keycloak_client import KeycloakAdminClient
from inscriptions.models import AuditLog, Organisme
from inscriptions.services import legacy_writer, mirror

logger = logging.getLogger(__name__)

STATUT_CREE = "cree"
STATUT_ADOPTE = "adopte"
STATUT_EXISTANT = "existant"


class CreationImpossible(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Resultat:
    organisme: Organisme
    #: ``cree`` : nouvelle ligne bib_organismes ; ``adopte`` : la ligne existait dans
    #: la base historique mais pas ici ; ``existant`` : déjà dans le référentiel.
    statut: str


def normaliser_nom(nom: str) -> str:
    return " ".join((nom or "").split())


def _cle(nom: str) -> str:
    return normaliser_nom(nom).casefold()


def _existant_local(nom: str) -> Organisme | None:
    """Organisme du référentiel portant ce nom, aux espaces et à la casse près.

    Les noms de bib_organismes ont des espaces parasites (voir
    ``legacy_writer.find_organisme``), d'où la comparaison en Python plutôt qu'un
    ``iexact``. Quelques centaines de lignes : le coût est négligeable.
    """
    cle = _cle(nom)
    for org in Organisme.objects.only("id_organisme", "nom_organisme"):
        if _cle(org.nom_organisme) == cle:
            return Organisme.objects.get(pk=org.pk)
    return None


def _slug_libre(nom: str, id_organisme: int, kc: KeycloakAdminClient | None) -> str:
    """Slug du groupe ``/organismes/<slug>``, garanti propre à cet organisme.

    Deux noms différents peuvent donner le même slug (accents, ponctuation). Un slug
    partagé ferait de deux organismes un seul groupe Keycloak, et
    ``ensure_organisme_group`` réécrirait les attributs de l'un avec ceux de l'autre.
    On vérifie donc le référentiel local et, quand Keycloak est joignable, les
    groupes existants — certains organismes y ont un groupe sans ligne locale.
    """
    base = slugify(nom)[:190] or "org"
    candidat = base
    if Organisme.objects.filter(keycloak_slug=candidat).exclude(pk=id_organisme).exists():
        candidat = f"{base}-{id_organisme}"
    elif kc is not None:
        racine = (getattr(settings, "KEYCLOAK_GROUP_ORGANISMES", "organismes") or "organismes").strip("/")
        groupe = kc.find_group_by_path(f"/{racine}/{candidat}")
        if groupe:
            attrs = (kc.get_group(groupe["id"]) or {}).get("attributes") or {}
            ids = attrs.get("id_organisme") or []
            if [str(i) for i in ids] != [str(id_organisme)]:
                candidat = f"{base}-{id_organisme}"
    return candidat


def creer_organisme(nom: str, actor_sub: str) -> Resultat:
    nom = normaliser_nom(nom)
    if len(nom) < 3:
        raise CreationImpossible("Le nom de l'organisme doit comporter au moins trois caractères.")
    if len(nom) > 500:
        raise CreationImpossible("Le nom de l'organisme ne peut pas dépasser 500 caractères.")

    deja = _existant_local(nom)
    if deja is not None:
        return Resultat(deja, STATUT_EXISTANT)

    # Sans base historique, l'organisme n'aurait pas d'id_organisme valable :
    # t_roles.id_organisme le référence, et la création de compte de chacun de ses
    # membres échouerait.
    if not legacy_writer.is_enabled():
        raise CreationImpossible(
            "Création impossible : la base historique n'est pas configurée sur ce serveur."
        )

    kc = KeycloakAdminClient() if settings.KEYCLOAK_SYNC_ENABLED else None

    with mirror.atomic_mirror():
        existant = legacy_writer.find_organisme(nom_organisme=nom)
        statut = STATUT_ADOPTE
        if existant is None:
            existant = legacy_writer.create_organisme(nom_organisme=nom)
            statut = STATUT_CREE

        org = Organisme.objects.filter(pk=existant.id_organisme).first()
        if org is not None:
            # La ligne historique était déjà reprise ici sous un autre libellé :
            # c'est bien le même organisme, on ne touche à rien.
            return Resultat(org, STATUT_EXISTANT)

        org = Organisme.objects.create(
            id_organisme=existant.id_organisme,
            uuid_organisme=existant.uuid_organisme or "",
            nom_organisme=nom,
            keycloak_slug=_slug_libre(nom, existant.id_organisme, kc),
        )
        AuditLog.objects.create(
            actor_sub=actor_sub or "",
            action="organisme_cree",
            payload={
                "id_organisme": org.id_organisme,
                "nom_organisme": org.nom_organisme,
                "keycloak_slug": org.keycloak_slug,
                "statut": statut,
            },
        )
    logger.info("Organisme %s « %s » (%s)", org.id_organisme, org.nom_organisme, statut)
    return Resultat(org, statut)
