"""Projets partages (3.0).

Un projet regroupe des taches confiees a plusieurs comptes Taskflow : une
fete, un demenagement, un dossier a plusieurs. Toutes les regles du partage
vivent ici ; main.py ne fait que les appeler.

Principe : une tache de projet appartient a la personne qui doit la faire
(Task.user_id). Rien d'autre ne change pour elle -- tableau de bord,
Planning, rappels, estimation apprise sur SON historique. Les routes
/tasks/... restent filtrees sur le compte connecte : personne ne peut
modifier la tache d'un autre.

Ce que les membres voient des taches des autres, sur la page du projet :
l'intitule, l'echeance, la duree prevue, le statut et le nom de la personne.
Jamais les notes, le temps passe, les fichiers, la categorie ni les etapes.

Quand une tache change de mains (reattribution, depart, compte supprime),
elle part avec son intitule, son echeance, sa duree prevue et ses etapes.
Les notes, le temps passe et les fichiers -- ce qui appartient a la personne
qui l'avait -- sont effaces, sinon le nouveau titulaire les lirait.

Droits :
  - proprietaire : inviter, retirer un membre, renommer, supprimer le
    projet, ajouter une tache pour n'importe qui, reattribuer ou retirer
    n'importe quelle tache du projet ;
  - membre : ajouter une tache (pour lui ou un autre membre), donner l'une
    de SES taches a un autre membre, changer son nom, quitter le projet.
"""

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import i18n
from .config import settings
from .i18n import t, tm
from .models import (
    PROJET_ACTIF,
    PROJET_INVITE,
    PROJET_MEMBRE,
    PROJET_PROPRIETAIRE,
    STATUS_DONE,
    Attachment,
    Project,
    ProjectMember,
    Task,
    TaskAttribute,
    TimeEntry,
    User,
)
from .utils import une_ligne

log = logging.getLogger("taskflow.projets")

INVITATION_JOURS = 14
MAX_MEMBRES = 20          # invitations en attente comprises
MAX_PROJETS = 50          # projets dont on est proprietaire
NOM_MAX = 40


# --- noms -------------------------------------------------------------------

def nom_par_defaut(user: User) -> str:
    """« marie.dupont@x.test » -> « Marie.dupont » : un point de depart, que
    chacun change en rejoignant le projet."""
    debut = (user.email or "").split("@", 1)[0][:NOM_MAX] or "?"
    return debut[:1].upper() + debut[1:]


def nettoyer_nom(nom: str, user: User) -> str:
    return une_ligne(nom, NOM_MAX).strip() or nom_par_defaut(user)


# --- lecture -----------------------------------------------------------------

def adhesion(db: Session, projet_id: int, user: User) -> ProjectMember | None:
    """La ligne de membre ACTIF de ce compte dans ce projet, sinon None.
    C'est le seul controle d'acces : tout passe par ici."""
    return db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == projet_id,
            ProjectMember.user_id == user.id,
            ProjectMember.status == PROJET_ACTIF,
        )
    ).scalar_one_or_none()


def mes_projets(db: Session, user: User) -> list[dict]:
    lignes = db.execute(
        select(ProjectMember, Project)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(ProjectMember.user_id == user.id, ProjectMember.status == PROJET_ACTIF)
        .order_by(Project.created_at.desc())
    ).all()
    resultat = []
    for membre, projet in lignes:
        total, faites = avancement(db, projet.id)
        resultat.append({
            "projet": projet, "moi": membre, "total": total, "faites": faites,
            "membres": sum(1 for m in projet.members if m.status == PROJET_ACTIF),
            "a_moi": db.scalar(select(func.count(Task.id)).where(
                Task.project_id == projet.id, Task.user_id == user.id,
                Task.status != STATUS_DONE)) or 0,
        })
    return resultat


def avancement(db: Session, projet_id: int) -> tuple[int, int]:
    total = db.scalar(select(func.count(Task.id)).where(Task.project_id == projet_id)) or 0
    faites = db.scalar(select(func.count(Task.id)).where(
        Task.project_id == projet_id, Task.status == STATUS_DONE)) or 0
    return total, faites


def _limite_invitation() -> datetime:
    return datetime.now() - timedelta(days=INVITATION_JOURS)


def invitation_expiree(inv: ProjectMember) -> bool:
    return inv.invited_at < _limite_invitation()


def invitations_pour(db: Session, user: User) -> list[ProjectMember]:
    """Invitations en attente pour ce compte : par adresse, pour couvrir un
    compte cree apres l'invitation. Seule une adresse confirmee compte --
    sinon il suffirait de s'inscrire avec l'adresse de quelqu'un pour lire
    ses invitations."""
    if user.email_verified_at is None:
        return []
    return db.execute(
        select(ProjectMember)
        .where(
            ProjectMember.status == PROJET_INVITE,
            ProjectMember.invited_email == (user.email or "").lower(),
            ProjectMember.invited_at >= _limite_invitation(),
        )
        .order_by(ProjectMember.invited_at.desc())
    ).scalars().all()


def invitation_pour(db: Session, inv_id: int, user: User) -> ProjectMember | None:
    for inv in invitations_pour(db, user):
        if inv.id == inv_id:
            return inv
    return None


def taches(db: Session, projet: Project) -> list[Task]:
    return db.execute(
        select(Task).where(Task.project_id == projet.id)
        .order_by(Task.status == STATUS_DONE, Task.deadline.is_(None),
                  Task.deadline, Task.id)
    ).scalars().all()


def vue(db: Session, projet: Project, moi: ProjectMember) -> dict:
    """Tout ce que la page du projet affiche, deja trie. Les taches des
    autres sont reduites a ce que les membres ont le droit de voir : le
    gabarit ne recoit meme pas les notes."""
    actifs = [m for m in projet.members if m.status == PROJET_ACTIF]
    noms = {m.user_id: m.display_name for m in actifs}
    groupes = {m.user_id: [] for m in actifs}
    for tache in taches(db, projet):
        groupes.setdefault(tache.user_id, []).append({
            "id": tache.id,
            "titre": tache.title,
            "echeance": tache.deadline,
            "en_retard": tache.is_overdue,
            "minutes": tache.estimated_minutes,
            "faite": tache.status == STATUS_DONE,
            "a_moi": tache.user_id == moi.user_id,
        })
    personnes = []
    # Moi d'abord, puis le proprietaire, puis les autres dans l'ordre d'arrivee.
    ordre = sorted(actifs, key=lambda m: (m.user_id != moi.user_id,
                                          m.role != PROJET_PROPRIETAIRE, m.id))
    for m in ordre:
        liste = groupes.get(m.user_id, [])
        personnes.append({
            "membre": m, "nom": noms.get(m.user_id, "?"), "taches": liste,
            "reste": sum((x["minutes"] or 0) for x in liste if not x["faite"]),
        })
    total, faites = avancement(db, projet.id)
    return {
        "personnes": personnes,
        "membres": actifs,
        # Les adresses invitees ne sont montrees qu'au proprietaire, qui les
        # a saisies ; les autres membres voient seulement combien il y en a.
        "invitations": [m for m in projet.members
                        if m.status == PROJET_INVITE and not invitation_expiree(m)],
        # 3.5 : le User ID de chaque invite, a la place de son adresse.
        "codes_invites": {m.id: code_invite(db, m) for m in projet.members
                          if m.status == PROJET_INVITE and not invitation_expiree(m)},
        "total": total,
        "faites": faites,
        "pour_cent": round(faites * 100 / total) if total else 0,
        "reste": sum(p["reste"] for p in personnes),
    }


# --- creation, invitations ---------------------------------------------------

def creer(db: Session, user: User, nom: str, mon_nom: str,
          modele: str | None = None) -> Project | None:
    from .modeles_projet import cle_valide
    deja = db.scalar(select(func.count(Project.id)).where(Project.owner_id == user.id)) or 0
    if deja >= MAX_PROJETS:
        return None
    projet = Project(owner_id=user.id, name=une_ligne(nom, 120).strip(),
                     modele=cle_valide(modele))
    projet.members.append(ProjectMember(
        user_id=user.id, invited_email=(user.email or "").lower(),
        role=PROJET_PROPRIETAIRE, status=PROJET_ACTIF,
        display_name=nettoyer_nom(mon_nom, user), joined_at=datetime.now(),
    ))
    db.add(projet)
    db.commit()
    return projet


def inviter(db: Session, projet: Project, email: str) -> tuple[ProjectMember | None, str]:
    """Renvoie (invitation, "") ou (None, raison). La reponse ne depend
    jamais de l'existence d'un compte a cette adresse."""
    email = (email or "").strip().lower()
    occupes = [m for m in projet.members
               if not (m.status == PROJET_INVITE and invitation_expiree(m))]
    if any(m.invited_email == email or (m.user and m.user.email == email) for m in occupes):
        return None, t("Cette adresse est deja dans le projet (membre ou invitation en attente).")
    if len(occupes) >= MAX_MEMBRES:
        return None, t("Un projet compte au plus {0} personnes, invitations comprises.", MAX_MEMBRES)
    # Une invitation expiree a la meme adresse est remplacee, pas empilee.
    for m in list(projet.members):
        if m.status == PROJET_INVITE and m.invited_email == email:
            projet.members.remove(m)
    inv = ProjectMember(invited_email=email, role=PROJET_MEMBRE, status=PROJET_INVITE,
                        invited_at=datetime.now())
    projet.members.append(inv)
    db.commit()
    return inv, ""


USER_CODE_MAX = 20


def compte_par_code(db: Session, code: str) -> User | None:
    """3.5 : le compte qui porte ce User ID (casse ignoree), s'il est
    utilisable -- adresse confirmee, pas suspendu. Un compte suspendu ou
    jamais confirme repond « n'existe pas », comme un code inconnu."""
    code = (code or "").strip()[:USER_CODE_MAX]
    if not code:
        return None
    user = db.execute(
        select(User).where(func.lower(User.user_code) == code.lower())
    ).scalar_one_or_none()
    if user is None or user.email_verified_at is None or user.suspended_at is not None:
        return None
    return user


def inviter_par_code(db: Session, projet: Project, moi: User,
                     code: str) -> tuple[ProjectMember | None, User | None, str]:
    """3.5 : invitation par User ID. Renvoie (invitation, compte, "") ou
    (None, None, raison). Contrairement a l'invitation par adresse, la
    reponse dit si le code existe : c'est le but (« le user n'existe pas »).
    Le nombre d'essais est limite par la route (ratelimit)."""
    cible = compte_par_code(db, code)
    if cible is None:
        return None, None, t("Le User ID « {0} » n'existe pas. Verifie-le aupres de la personne.", (code or "").strip()[:USER_CODE_MAX])
    if cible.id == moi.id:
        return None, None, t("C'est ton propre User ID.")
    occupes = [m for m in projet.members
               if not (m.status == PROJET_INVITE and invitation_expiree(m))]
    if any(m.user_id == cible.id or m.invited_email == (cible.email or "").lower()
           for m in occupes):
        return None, None, t("{0} est deja dans le projet (membre ou invitation en attente).", cible.user_code)
    inv, raison = inviter(db, projet, cible.email)
    if inv is None:
        return None, None, raison
    return inv, cible, ""


def code_invite(db: Session, inv: ProjectMember) -> str:
    """Ce que le proprietaire voit d'une invitation en attente : le User ID
    du compte invite. Les anciennes invitations par adresse (avant la 3.5)
    gardent leur adresse, que le proprietaire avait saisie lui-meme."""
    user = db.execute(
        select(User).where(func.lower(User.email) == inv.invited_email)
    ).scalar_one_or_none()
    return user.user_code if user is not None and user.user_code else inv.invited_email


def destinataire(db: Session, email: str) -> User | None:
    """Le compte a prevenir par mail, s'il existe, a une adresse confirmee
    et n'est pas suspendu. Sinon personne : rien ne part vers une adresse
    qui n'a pas ete verifiee (page confidentialite)."""
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if user is None or user.email_verified_at is None or user.suspended_at is not None:
        return None
    return user


def accepter(db: Session, inv: ProjectMember, user: User, nom: str) -> None:
    inv.user_id = user.id
    inv.status = PROJET_ACTIF
    inv.joined_at = datetime.now()
    inv.display_name = nettoyer_nom(nom, user)
    db.commit()


def refuser(db: Session, inv: ProjectMember) -> None:
    db.delete(inv)
    db.commit()


# --- taches ------------------------------------------------------------------

def _effacer_le_personnel(db: Session, tache: Task) -> None:
    """Ce qui appartient a la personne qui avait la tache ne la suit pas :
    notes, temps passe, fichiers, categorie (les categories sont propres a
    chaque compte) et les informations qui en dependent."""
    tache.notes = ""
    tache.category_id = None
    tache.variant = ""
    tache.quantity = 1
    tache.reminder_sent_at = None
    tache.reminder_days_before = tache.reminder_every_days = None
    tache.reminder_hour = tache.reminder_minute = None
    db.execute(delete(TaskAttribute).where(TaskAttribute.task_id == tache.id))
    db.execute(delete(TimeEntry).where(TimeEntry.task_id == tache.id))
    if db.scalar(select(func.count(Attachment.id)).where(Attachment.task_id == tache.id)):
        db.execute(delete(Attachment).where(Attachment.task_id == tache.id))
        shutil.rmtree(Path(settings.upload_dir) / f"task_{tache.id}", ignore_errors=True)
    db.expire(tache, ["attributes", "time_entries", "attachments"])


def ajouter_tache(db: Session, projet: Project, pour: ProjectMember, titre: str,
                  echeance: datetime | None, minutes: int | None) -> Task:
    tache = Task(user_id=pour.user_id, project_id=projet.id,
                 title=une_ligne(titre, 200).strip(), deadline=echeance,
                 estimated_minutes=minutes)
    db.add(tache)
    db.commit()
    return tache


def reattribuer(db: Session, tache: Task, vers: ProjectMember) -> bool:
    """False si rien n'a change (meme personne, ou tache deja terminee :
    une tache faite reste a qui l'a faite, c'est son historique)."""
    if tache.status == STATUS_DONE or tache.user_id == vers.user_id:
        return False
    _effacer_le_personnel(db, tache)
    tache.user_id = vers.user_id
    db.commit()
    return True


def _rendre(db: Session, projet: Project, user_id: int) -> int:
    """Depart d'un membre : ses taches en cours reviennent au proprietaire,
    ses taches terminees lui restent, hors du projet."""
    rendues = 0
    for tache in db.execute(select(Task).where(
            Task.project_id == projet.id, Task.user_id == user_id)).scalars().all():
        if tache.status == STATUS_DONE:
            tache.project_id = None
        else:
            _effacer_le_personnel(db, tache)
            tache.user_id = projet.owner_id
            rendues += 1
    return rendues


def retirer_membre(db: Session, projet: Project, membre: ProjectMember) -> int:
    """Retrait par le proprietaire ou depart volontaire. Le proprietaire ne
    peut pas partir : il supprime le projet."""
    if membre.role == PROJET_PROPRIETAIRE:
        return 0
    rendues = _rendre(db, projet, membre.user_id) if membre.user_id else 0
    # 3.3 : ses groupes du budget gardent son nom, sans responsable actif.
    from .budget import liberer_responsable
    liberer_responsable(db, membre)
    db.delete(membre)
    db.commit()
    return rendues


def supprimer_projet(db: Session, projet: Project) -> None:
    """Chacun garde ses taches, comme des taches personnelles."""
    for tache in db.execute(select(Task).where(Task.project_id == projet.id)).scalars():
        tache.project_id = None
    db.delete(projet)
    db.commit()


def avant_suppression_compte(db: Session, user: User) -> None:
    """A appeler avant tout db.delete(user) : les projets dont il est
    proprietaire disparaissent (les autres gardent leurs taches), et ses
    taches en cours dans les projets des autres reviennent a leur
    proprietaire -- sans ses notes, son temps ni ses fichiers."""
    for projet in db.execute(select(Project).where(Project.owner_id == user.id)).scalars().all():
        supprimer_projet(db, projet)
    for membre in db.execute(select(ProjectMember).where(
            ProjectMember.user_id == user.id)).scalars().all():
        retirer_membre(db, membre.project, membre)
    # Invitations en attente adressees a ce compte : son adresse n'a plus a
    # rester dans la base.
    db.execute(delete(ProjectMember).where(
        ProjectMember.status == PROJET_INVITE,
        ProjectMember.invited_email == (user.email or "").lower()))
    db.commit()


def purger_invitations(db: Session) -> int:
    """Tache quotidienne : une invitation expiree n'a plus de raison de
    garder une adresse mail en base."""
    resultat = db.execute(delete(ProjectMember).where(
        ProjectMember.status == PROJET_INVITE,
        ProjectMember.invited_at < _limite_invitation()))
    db.commit()
    return resultat.rowcount or 0


# --- mails -------------------------------------------------------------------

MAIL_INVITATION = """Bonjour,

{qui} t'invite dans le projet « {projet} » sur Taskflow.

Les membres d'un projet se repartissent des taches : chacun voit les
siennes dans son tableau de bord et son Planning, et tout le monde suit
l'avancement. Les autres verront le nom que tu choisis, pas ton adresse.

Pour accepter ou refuser :

  {lien}

L'invitation reste valable {jours} jours."""

MAIL_ATTRIBUTION = """Bonjour,

{qui} t'a confie une tache dans le projet « {projet} » :

  {titre}{echeance}

Elle est dans ta liste de taches, avec tes rappels habituels :

  {lien}"""


def _base() -> str:
    return settings.base_url.rstrip("/")


def mail_invitation(projet: Project, qui: str, user: User) -> tuple[str, str]:
    with i18n.en_langue(user.lang):
        return (t("Taskflow : invitation au projet « {0} »", projet.name),
                tm(MAIL_INVITATION, qui=qui, projet=projet.name,
                   lien=f"{_base()}/projets", jours=INVITATION_JOURS))


def mail_attribution(projet: Project, tache: Task, qui: str, user: User) -> tuple[str, str]:
    from .utils import fmt_date
    with i18n.en_langue(user.lang):
        echeance = ("\n  " + t("echeance : {0}", fmt_date(tache.deadline))) if tache.deadline else ""
        return (t("Taskflow : nouvelle tache dans « {0} »", projet.name),
                tm(MAIL_ATTRIBUTION, qui=qui, projet=projet.name, titre=tache.title,
                   echeance=echeance, lien=f"{_base()}/tasks/{tache.id}/edit"))
