from datetime import datetime, time, timedelta

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import relationship

from .db import Base

STATUS_TODO = "todo"
STATUS_DOING = "doing"
STATUS_DONE = "done"

# Roles d'un champ de categorie.
#   variant  : la valeur affine l'estimation (Reunion != Redaction)
#   quantity : la valeur multiplie l'estimation (minutes par unite x quantite)
#   info     : simple information, stockee et affichee, sans effet sur le calcul
# Point de depart du calcul de la prochaine occurrence d'une tache recurrente.
#   deadline   : on part de l'echeance prevue -> le rythme reste regulier meme
#                si on prend du retard (loyer, sauvegarde mensuelle)
#   completion : on part de la date de realisation -> l'intervalle est toujours
#                respecte (vidange tous les 6 mois a partir de la derniere)
REPEAT_FROM_DEADLINE = "deadline"
REPEAT_FROM_COMPLETION = "completion"
REPEAT_FROM_LABELS = {
    REPEAT_FROM_DEADLINE: "a partir de l'echeance prevue",
    REPEAT_FROM_COMPLETION: "a partir de la date de realisation",
}

ROLE_VARIANT = "variant"
ROLE_QUANTITY = "quantity"
ROLE_INFO = "info"
ROLES = (ROLE_VARIANT, ROLE_QUANTITY, ROLE_INFO)

# --- activites -----------------------------------------------------------
# Coiffeur, volley, rendez-vous : ce qui occupe une plage horaire sans etre
# du travail. Volontairement une entite a part et non une tache deguisee :
# une activite n'a ni duree reelle, ni chronometre, ni etapes, et surtout
# elle ne doit jamais entrer dans l'apprentissage des estimations. Un volley
# hebdomadaire melange aux taches ferait croire a l'estimateur qu'on sait
# fabriquer quelque chose en 1h30 tous les mardis.
ACTIVITY_KINDS = ("Sport", "Rendez-vous", "Perso", "Famille", "Administratif")

# Recurrence d'une activite. Le systeme des taches recurrentes ne convient
# pas ici : il cree l'occurrence suivante au moment ou l'on *termine* la
# precedente, or un volley ne se termine jamais. D'ou une vraie regle
# hebdomadaire, depliee a l'affichage (voir app/activities.py).
ACTIVITY_REPEAT_NONE = "none"
ACTIVITY_REPEAT_WEEKLY = "weekly"
ACTIVITY_REPEATS = (ACTIVITY_REPEAT_NONE, ACTIVITY_REPEAT_WEEKLY)

ROLE_LABELS = {
    ROLE_VARIANT: "Type - affine l'estimation",
    ROLE_QUANTITY: "Quantite - multiplie l'estimation",
    ROLE_INFO: "Information seule",
}

# Champs pre-remplis a la creation d'une categorie dont le nom contient la cle.
# Tout reste modifiable ensuite depuis les reglages.
# Modeles de champs appliques aux categories creees automatiquement.
#
# Les options restent volontairement larges : elles ne sont qu'un point de
# depart, modifiable depuis les reglages, et chaque valeur saisie a la main
# vient s'ajouter a la liste. Des options trop precises -- celles d'un metier
# ou d'un centre d'interet particulier -- obligeraient chaque nouvel arrivant
# a commencer par faire le menage.
#
# Le role « variant » compte : c'est sur cette valeur que l'estimation
# apprend separement. Mieux vaut donc quelques familles distinctes qu'une
# longue liste ou chaque ligne n'aurait qu'une ou deux taches a son actif.
DEFAULT_FIELDS = {
    # Cinq options generiques par categorie de depart, « Autre » compris :
    # assez pour que l'estimation apprenne par famille, assez larges pour
    # parler a n'importe qui (version distribuee).
    "travail": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Réunion\nProjet\nSuivi client\nRédaction\nAutre",
        },
    ],
    "work": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Meeting\nProject\nClient follow-up\nWriting\nOther",
        },
    ],
    "perso": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Maison\nRendez-vous\nFamille\nLoisirs\nAutre",
        },
    ],
    # Meme modele pour un compte cree en anglais (categorie « Personal »).
    "personal": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Home\nAppointment\nFamily\nLeisure\nOther",
        },
    ],
    "administratif": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Factures\nImpôts\nBanque\nAssurances\nAutre",
        },
    ],
    "administrative": [
        {
            "label": "Type",
            "role": ROLE_VARIANT,
            "options": "Bills\nTaxes\nBanking\nInsurance\nOther",
        },
    ],
}

# Categories de depart d'un compte neuf, dans sa langue. Ce sont des donnees
# de la personne, pas de l'interface : creees une fois dans la langue de
# l'inscription, elles ne changent plus si la langue change ensuite.
DEFAULT_CATEGORIES = {
    "fr": ("Travail", "Personnelle", "Administratif"),
    "en": ("Work", "Personal", "Administrative"),
}


def default_fields_for(category_name: str) -> list[dict]:
    """Modele de champs applique a une categorie qui vient d'etre creee.

    Un mot du nom doit COMMENCER par la cle : « Personnelle » et « Projets
    perso » recoivent le modele « perso », mais « Network » ou « Homework »
    ne recoivent pas celui de « work »."""
    import re
    mots = re.findall(r"[^\W_]+", (category_name or "").lower())
    # La cle la plus longue d'abord : « personal » commence par « perso ».
    for key in sorted(DEFAULT_FIELDS, key=len, reverse=True):
        if any(m.startswith(key) for m in mots):
            return DEFAULT_FIELDS[key]
    return []


def _nouveau_secret_session() -> str:
    import secrets
    return secrets.token_hex(16)


class User(Base):
    __tablename__ = "users"
    # AUTOINCREMENT : un numero de compte supprime n'est jamais redonne a un
    # nouveau compte (sur une base neuve ; les bases existantes sont
    # protegees par session_nonce ci-dessous).
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.now)

    # preferences
    email_reminders = Column(Boolean, default=True, nullable=False)
    reminder_days_before = Column(Integer, default=1, nullable=False)
    # relance : 1 = tous les jours, 2 = un jour sur deux, etc.
    reminder_every_days = Column(Integer, default=1, nullable=False)
    reminder_hour = Column(Integer, default=8, nullable=False)
    reminder_minute = Column(Integer, default=0, nullable=False)
    daily_capacity_minutes = Column(Integer, default=360, nullable=False)

    # Recap du matin : un seul mail par jour, independant des rappels par
    # tache. Son suivi vit sur le compte et non sur les taches -- partager
    # `reminder_sent_at` ferait que l'envoi de 9h remettrait le compteur a
    # zero et bloquerait le rappel de 7h30 du lendemain.
    digest_enabled = Column(Boolean, default=True, nullable=False)
    digest_hour = Column(Integer, default=9, nullable=False)
    digest_minute = Column(Integer, default=0, nullable=False)
    digest_sent_at = Column(DateTime, nullable=True)

    # Jours travailles, du lundi au dimanche : « 1111110 » = repos le dimanche.
    # Un masque de 7 caracteres plutot que sept colonnes booleennes : ca se lit
    # d'un coup d'oeil dans la base et ca s'ajoute en une seule migration.
    # Sans cette information, la replanification proposerait de rattraper le
    # retard un dimanche matin.
    work_days = Column(String(7), default="1111110", nullable=False)

    # 3.8.5 : conges, jours feries, fermeture de fin d'annee (table days_off).
    # Pendant ces jours : capacite nulle, et par defaut ni rappel ni recap.
    # La veille et la semaine d'avant, le recap du matin les annonce.
    pause_mails_off = Column(Boolean, default=True, nullable=False)
    notify_days_off = Column(Boolean, default=True, nullable=False)

    # Date a laquelle la presentation d'accueil a ete refermee. NULL = elle
    # n'a jamais ete vue, donc elle s'affiche. Une date plutot qu'un booleen :
    # savoir *quand* quelqu'un a decouvert l'outil aide a interpreter ses
    # premieres semaines d'estimations.
    onboarded_at = Column(DateTime, nullable=True)

    # Derniere connexion reussie. Sert uniquement a reperer les comptes
    # dormants : ce n'est pas un journal de frequentation, une seule date est
    # conservee et elle est ecrasee a chaque connexion.
    last_login_at = Column(DateTime, nullable=True)
    # Date de l'avertissement d'inactivite, remise a NULL des que la personne
    # revient. Sans elle, un compte pourrait etre supprime sans que son
    # proprietaire ait jamais ete prevenu.
    inactivity_warned_at = Column(DateTime, nullable=True)
    # 2.7 -- accord donne dans la demande d'acces pour un retour apres
    # quelques semaines, et date a laquelle ce retour a ete demande (une fois).
    feedback_ok = Column(Boolean, default=False, nullable=False)
    feedback_asked_at = Column(DateTime, nullable=True)
    # Capacite et jours travailles confirmes par la personne (accueil ou
    # reglages). NULL = valeurs par defaut jamais revues.
    capacity_set_at = Column(DateTime, nullable=True)
    # Compte suspendu par l'administrateur : plus de connexion ni de mails,
    # donnees conservees. NULL = actif.
    suspended_at = Column(DateTime, nullable=True)
    # 2.8 -- jour de la derniere visite (minuit de ce jour-la, pas l'heure),
    # mis a jour au plus une fois par jour. Une session reste ouverte des
    # semaines : la date de connexion seule ne dit pas qui utilise l'outil.
    last_active_at = Column(DateTime, nullable=True)
    # Date de confirmation de l'adresse mail. NULL = jamais confirmee : le
    # compte ne peut rien faire d'autre qu'attendre le lien, et il est
    # supprime au bout de UNVERIFIED_DELETE_DAYS. Les comptes anterieurs a
    # cette colonne sont marques confirmes par la migration (voir db.py).
    email_verified_at = Column(DateTime, nullable=True)
    # Derniere annonce de nouveautes vue et refermee. Les annonces publiees
    # apres celle-ci s'affichent a la prochaine visite. Un compte neuf part
    # de la plus recente : il n'a rien a rattraper, tout est neuf pour lui.
    last_seen_announcement_id = Column(Integer, nullable=True)
    # Generation des sessions : relevee par « me deconnecter partout », et
    # a chaque changement ou reinitialisation du mot de passe. Tout cookie
    # portant un numero plus ancien est refuse (voir auth.current_user_any).
    session_version = Column(Integer, default=1, nullable=False)
    # Secret aleatoire propre a CE compte, recopie dans le cookie et dans
    # les liens de changement d'adresse. Un compte cree plus tard, meme s'il
    # recevait le meme numero, a un autre secret : un vieux cookie ou un
    # vieux lien ne peut jamais ouvrir un autre compte.
    session_nonce = Column(String(32), default=_nouveau_secret_session, nullable=True)
    # Langue de l'interface ET des mails envoyes a ce compte (fr / en).
    # Les mails partent hors de toute requete : sans cette colonne, on ne
    # saurait pas dans quelle langue ecrire.
    lang = Column(String(5), default="fr", nullable=False)

    # Apparence. "auto" suit le reglage du systeme ; les deux autres forcent.
    # Stocke par compte et non dans le navigateur : quelqu'un qui passe du
    # telephone a l'ordinateur retrouve son choix, et un reglage qu'il faut
    # refaire sur chaque appareil n'est pas un reglage.
    theme = Column(String(10), default="auto", nullable=False)
    # Couleur d'accent, en hexadecimal. Les boutons, les liens actifs et les
    # barres de charge la reprennent.
    accent = Column(String(7), default="#2F6F62", nullable=False)

    # Jeton secret du flux ICS. Il tient lieu de mot de passe : l'URL du flux
    # est consultable sans session, puisqu'un agenda ne sait pas se connecter.
    # Il se regenere depuis les reglages, ce qui invalide l'ancienne URL.
    ics_token = Column(String(64), nullable=True, unique=True, index=True)

    # 3.5 -- User ID public (« Thomas0326 ») : c'est lui qu'on partage pour
    # etre ajoute a un projet, a la place de l'adresse mail. Pose a la
    # creation du compte (voir _poser_user_code plus bas) et, pour les
    # comptes plus anciens, au demarrage (db.py).
    user_code = Column(String(20), nullable=True, unique=True, index=True)

    # 3.6 -- Faux pour un compte cree par « Continuer avec Google » : son
    # mot de passe est un aleatoire que personne ne connait. Il en choisit
    # un avec le lien « Mot de passe oublie », qui remet ce drapeau a vrai.
    # Tant qu'il est faux, on ne peut pas delier Google (plus aucun moyen
    # d'entrer dans le compte).
    has_password = Column(Boolean, nullable=False, default=True)

    # 3.6 : comptes Google (et plus tard Microsoft) relies a ce compte.
    identities = relationship(
        "UserIdentity", back_populates="user", cascade="all, delete-orphan"
    )
    categories = relationship(
        "Category", back_populates="user", cascade="all, delete-orphan"
    )
    tasks = relationship("Task", back_populates="user", cascade="all, delete-orphan")
    activities = relationship(
        "Activity", back_populates="user", cascade="all, delete-orphan",
        order_by="Activity.start_at",
    )
    # Charges avec le compte (selectin) : works_on() les consulte pour chaque
    # jour du planning, il ne faut pas une requete par jour.
    days_off = relationship(
        "DayOff", back_populates="user", cascade="all, delete-orphan",
        order_by="DayOff.start", lazy="selectin",
    )

    @property
    def work_mask(self) -> str:
        """Masque valide, meme si la colonne contient n'importe quoi."""
        mask = (self.work_days or "")[:7]
        if len(mask) != 7 or set(mask) - {"0", "1"}:
            return "1111110"
        return mask

    def works_on(self, day) -> bool:
        """day.weekday() : 0 = lundi ... 6 = dimanche.

        Un conge, un jour ferie ou la fermeture du bureau font de n'importe
        quel jour un jour non travaille (3.8.5)."""
        return self.work_mask[day.weekday()] == "1" and self.jour_off(day) is None

    def jour_off(self, day) -> "DayOff | None":
        """La periode de repos qui couvre ce jour, ou None."""
        if hasattr(day, "date") and callable(day.date):
            day = day.date()
        # Plusieurs periodes peuvent se chevaucher (Noel pendant la fermeture
        # de fin d'annee) : le motif le plus precis l'emporte a l'affichage.
        ordre = {"ferie": 0, "conge": 1, "fermeture": 2}
        trouvees = [p for p in self.days_off or () if p.couvre(day)]
        return min(trouvees, key=lambda p: ordre.get(p.kind, 9)) if trouvees else None

    @property
    def work_days_count(self) -> int:
        return self.work_mask.count("1")

    @property
    def reminder_time(self) -> time:
        return time(hour=self.reminder_hour or 0, minute=self.reminder_minute or 0)

    @property
    def reminder_time_str(self) -> str:
        return f"{self.reminder_hour or 0:02d}:{self.reminder_minute or 0:02d}"

    @property
    def digest_time(self) -> time:
        return time(hour=self.digest_hour or 0, minute=self.digest_minute or 0)

    @property
    def digest_time_str(self) -> str:
        return f"{self.digest_hour or 0:02d}:{self.digest_minute or 0:02d}"


class Feedback(Base):
    """Un retour laisse par un utilisateur.

    Conserve en base ET envoye par mail a l'administrateur. Le mail peut se
    perdre -- serveur SMTP indisponible, adresse non configuree, message
    classe en indesirable -- et un retour perdu est un retour qu'on ne
    saura jamais avoir recu. La base est la trace qui reste.

    Le lien vers le compte est en SET NULL : supprimer un compte ne doit pas
    effacer ce qu'il a pris le temps d'ecrire, mais son adresse est recopiee
    au moment de l'envoi pour rester lisible ensuite.
    """

    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    email = Column(String(255), default="", nullable=False)
    message = Column(Text, default="", nullable=False)
    created_at = Column(DateTime, default=datetime.now)
    handled = Column(Boolean, default=False, nullable=False)

    user = relationship("User")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_category_user_name"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(80), nullable=False)
    color = Column(String(7), default="#2F6F62", nullable=False)

    user = relationship("User", back_populates="categories")
    tasks = relationship("Task", back_populates="category")
    fields = relationship(
        "CategoryField",
        back_populates="category",
        cascade="all, delete-orphan",
        order_by="CategoryField.position, CategoryField.id",
    )


class CategoryField(Base):
    """Champ supplementaire affiche quand on choisit cette categorie."""

    __tablename__ = "category_fields"

    id = Column(Integer, primary_key=True)
    category_id = Column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label = Column(String(80), nullable=False)
    role = Column(String(16), default=ROLE_INFO, nullable=False)
    # une option par ligne ; vide = saisie libre
    options = Column(Text, default="", nullable=False)
    position = Column(Integer, default=0, nullable=False)

    category = relationship("Category", back_populates="fields")

    @property
    def choices(self) -> list[str]:
        return [
            line.strip() for line in (self.options or "").splitlines() if line.strip()
        ]

    def add_choice(self, value: str) -> None:
        """Memorise une valeur saisie a la main pour la reproposer plus tard."""
        value = (value or "").strip()
        if not value:
            return
        if value.lower() in {c.lower() for c in self.choices}:
            return
        self.options = "\n".join(self.choices + [value])


class TaskAttribute(Base):
    """Valeur saisie pour un champ de categorie, sur une tache donnee."""

    __tablename__ = "task_attributes"
    __table_args__ = (
        UniqueConstraint("task_id", "field_id", name="uq_attribute_task_field"),
    )

    id = Column(Integer, primary_key=True)
    task_id = Column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_id = Column(
        ForeignKey("category_fields.id", ondelete="CASCADE"), nullable=False
    )
    value = Column(String(200), default="", nullable=False)

    task = relationship("Task", back_populates="attributes")
    field = relationship("CategoryField")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id = Column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    title = Column(String(200), nullable=False)
    notes = Column(Text, default="")
    deadline = Column(DateTime, nullable=True, index=True)

    # Copies de la valeur du champ "variant" et du champ "quantity" de la
    # categorie. Denormalise volontairement : l'estimateur interroge ces deux
    # colonnes sans avoir a joindre task_attributes a chaque calcul.
    variant = Column(String(80), default="", nullable=False, index=True)
    quantity = Column(Integer, default=1, nullable=False)

    estimated_minutes = Column(Integer, nullable=True)  # ce que tu prevois
    actual_minutes = Column(Integer, nullable=True)     # ce que ca a reellement pris

    status = Column(String(16), default=STATUS_TODO, nullable=False, index=True)
    priority = Column(Integer, default=2, nullable=False)  # 1 haute, 2 normale, 3 basse

    created_at = Column(DateTime, default=datetime.now)
    completed_at = Column(DateTime, nullable=True)
    # date du DERNIER rappel envoye (et non plus "un rappel est parti")
    reminder_sent_at = Column(DateTime, nullable=True)

    # Reglages de rappel propres a cette tache. NULL = on suit les reglages
    # du compte. Chaque champ est independant : on peut ne personnaliser que
    # l'heure et garder la frequence par defaut.
    reminder_days_before = Column(Integer, nullable=True)
    reminder_every_days = Column(Integer, nullable=True)
    reminder_hour = Column(Integer, nullable=True)
    reminder_minute = Column(Integer, nullable=True)

    # Recurrence. NULL = tache unique. Voir REPEAT_FROM_* pour le point de
    # depart du calcul de la prochaine echeance.
    repeat_every_days = Column(Integer, nullable=True)
    repeat_from = Column(String(16), default=REPEAT_FROM_DEADLINE, nullable=True)

    # 3.0 : projet partage auquel la tache appartient (NULL = tache perso).
    project_id = Column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # reserve pour l'integration Google Agenda (phase 2) : on cree la colonne
    # maintenant pour ne pas avoir a migrer la base plus tard
    google_event_id = Column(String(255), nullable=True)

    user = relationship("User", back_populates="tasks")
    category = relationship("Category", back_populates="tasks")
    project = relationship("Project")
    attributes = relationship(
        "TaskAttribute", back_populates="task", cascade="all, delete-orphan"
    )
    subtasks = relationship(
        "Subtask",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="Subtask.position, Subtask.id",
    )
    attachments = relationship(
        "Attachment",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="Attachment.created_at",
    )
    time_entries = relationship(
        "TimeEntry",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="TimeEntry.started_at",
    )

    @property
    def is_overdue(self) -> bool:
        return (
            self.status != STATUS_DONE
            and self.deadline is not None
            and self.deadline < datetime.now()
        )

    # --- reglages de rappel effectifs -----------------------------------
    # On teste `is not None` et non la veracite : 0 jour avant l'echeance est
    # un reglage valide, alors que `or` le remplacerait par la valeur du compte.

    def eff_days_before(self, user: "User") -> int:
        if self.reminder_days_before is not None:
            return self.reminder_days_before
        return user.reminder_days_before or 0

    def eff_every_days(self, user: "User") -> int:
        if self.reminder_every_days is not None:
            return max(self.reminder_every_days, 1)
        return max(user.reminder_every_days or 1, 1)

    def eff_time(self, user: "User") -> time:
        if self.reminder_hour is not None:
            return time(hour=self.reminder_hour, minute=self.reminder_minute or 0)
        return user.reminder_time

    @property
    def has_custom_reminder(self) -> bool:
        return any(
            value is not None
            for value in (
                self.reminder_days_before,
                self.reminder_every_days,
                self.reminder_hour,
            )
        )

    @property
    def tracked_minutes(self) -> int:
        """Somme des creneaux enregistres, creneau en cours inclus."""
        return sum(e.minutes for e in self.time_entries)

    @property
    def has_running_entry(self) -> bool:
        return any(e.running for e in self.time_entries)

    @property
    def subtask_progress(self) -> int:
        """Pourcentage d'etapes cochees. 0 s'il n'y a pas d'etapes."""
        if not self.subtasks:
            return 0
        return round(sum(1 for s in self.subtasks if s.done) * 100 / len(self.subtasks))

    @property
    def subtasks_done(self) -> int:
        return sum(1 for s in self.subtasks if s.done)

    @property
    def is_recurring(self) -> bool:
        return bool(self.repeat_every_days)

    @property
    def variant_label(self) -> str:
        """« Peinture x4 » pour l'affichage dans les listes."""
        if not self.variant:
            return ""
        if (self.quantity or 1) > 1:
            return f"{self.variant} x{self.quantity}"
        return self.variant


class Subtask(Base):
    """Etape a l'interieur d'une tache : debit, assemblage, poncage, finition."""

    __tablename__ = "subtasks"

    id = Column(Integer, primary_key=True)
    task_id = Column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label = Column(String(200), nullable=False)
    done = Column(Boolean, default=False, nullable=False)
    position = Column(Integer, default=0, nullable=False)

    task = relationship("Task", back_populates="subtasks")


class Attachment(Base):
    """Fichier joint a une tache. Le contenu est sur le disque, pas en base."""

    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True)
    task_id = Column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stored_name = Column(String(255), nullable=False)   # nom sur le disque
    original_name = Column(String(255), nullable=False)  # nom lisible
    content_type = Column(String(100), default="", nullable=False)
    size_bytes = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.now)

    task = relationship("Task", back_populates="attachments")

    @property
    def is_image(self) -> bool:
        return self.content_type.startswith("image/")

    @property
    def size_label(self) -> str:
        from .i18n import langue

        # Octet / kilo-octet en francais, byte / kilobyte en anglais.
        o, ko, mo = ("B", "KB", "MB") if langue() == "en" else ("o", "Ko", "Mo")
        if self.size_bytes < 1024:
            return f"{self.size_bytes} {o}"
        if self.size_bytes < 1024 * 1024:
            return f"{self.size_bytes / 1024:.0f} {ko}"
        return f"{self.size_bytes / (1024 * 1024):.1f} {mo}"


class TimeEntry(Base):
    """Un creneau de travail : soit chronometre, soit saisi apres coup.

    Toujours rattachee a une tache. Un creneau en cours est un creneau dont
    la fin n'est pas encore renseignee.

    Pourquoi une table plutot qu'un simple champ « duree reelle » : le travail
    reel se fait en plusieurs fois, souvent sur plusieurs jours. Une somme de
    creneaux datés vaut mieux qu'un nombre saisi de memoire en fin de semaine,
    et c'est cette precision qui rend l'apprentissage des estimations fiable.
    """

    __tablename__ = "time_entries"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_id = Column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True, index=True)
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime, nullable=True)   # NULL = creneau en cours
    note = Column(String(200), default="", nullable=False)

    task = relationship("Task", back_populates="time_entries")

    @property
    def running(self) -> bool:
        return self.ended_at is None

    @property
    def minutes(self) -> int:
        """Duree du creneau. Un creneau en cours compte jusqu'a maintenant."""
        fin = self.ended_at or datetime.now()
        return max(int((fin - self.started_at).total_seconds() // 60), 0)

    @property
    def label(self) -> str:
        if self.task is not None:
            return self.task.title
        return "Creneau"

    @property
    def target_url(self) -> str:
        if self.task_id:
            return f"/tasks/{self.task_id}/edit"
        return "/"


class Activity(Base):
    """Ce qui occupe une plage horaire sans etre du travail.

    Coiffeur, volley, rendez-vous chez le comptable. L'activite apparait au
    calendrier et **retire du temps disponible** dans la journee, mais elle
    n'entre nulle part ailleurs : ni dans la liste des taches, ni dans
    l'apprentissage des durees,.

    La distinction est volontaire : une activite reduit la capacite, elle
    n'ajoute pas de charge. Ajouter 1h30 de volley a la charge de la journee
    afficherait « journee saturee » alors que la saturation ne vient pas du
    travail, et la replanification proposerait de decaler une tache a cause
    d'un rendez-vous chez le coiffeur.
    """

    __tablename__ = "activities"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = Column(String(200), nullable=False)
    kind = Column(String(40), default="Perso", nullable=False)

    # Date ET heure de la premiere occurrence. Pour une serie hebdomadaire,
    # l'heure de celle-ci vaut pour toutes les suivantes : un volley a 18 h
    # reste a 18 h chaque semaine.
    start_at = Column(DateTime, nullable=False, index=True)
    duration_minutes = Column(Integer, default=60, nullable=False)

    repeat_kind = Column(String(16), default=ACTIVITY_REPEAT_NONE, nullable=False)
    # Masque des jours, du lundi au dimanche : « 0101000 » = mardi et jeudi.
    # Meme format que User.work_days, pour ne pas avoir deux conventions de
    # jours de la semaine dans le meme projet.
    repeat_weekdays = Column(String(7), default="", nullable=False)
    # Fin de serie, incluse. NULL = la serie ne s'arrete pas.
    repeat_until = Column(Date, nullable=True)

    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)

    user = relationship("User", back_populates="activities")
    skips = relationship(
        "ActivitySkip",
        back_populates="activity",
        cascade="all, delete-orphan",
        order_by="ActivitySkip.day",
    )

    @property
    def minutes(self) -> int:
        return max(self.duration_minutes or 0, 0)

    @property
    def end_at(self) -> datetime:
        return self.start_at + timedelta(minutes=self.minutes)

    @property
    def is_recurring(self) -> bool:
        return self.repeat_kind == ACTIVITY_REPEAT_WEEKLY

    @property
    def weekday_mask(self) -> str:
        """Masque valide. Vide ou incoherent = le jour de la premiere seance.

        Une serie hebdomadaire sans aucun jour coche ne produirait aucune
        occurrence : elle disparaitrait de l'agenda sans rien dire. On retombe
        donc sur le jour de `start_at`, qui est ce que la personne avait en
        tete en creant l'activite.
        """
        mask = (self.repeat_weekdays or "")[:7]
        if len(mask) != 7 or set(mask) - {"0", "1"} or "1" not in mask:
            jour = self.start_at.weekday() if self.start_at else 0
            return "".join("1" if i == jour else "0" for i in range(7))
        return mask

    @property
    def weekdays(self) -> list[int]:
        return [i for i, c in enumerate(self.weekday_mask) if c == "1"]

    @property
    def weekdays_label(self) -> str:
        from .utils import days_short

        jours = days_short()
        return ", ".join(jours[i] for i in self.weekdays)

    @property
    def time_label(self) -> str:
        """« 18:00 - 19:30 »"""
        return f"{self.start_at:%H:%M} - {self.end_at:%H:%M}"

    @property
    def skipped_days(self) -> set:
        return {s.day for s in self.skips}

    @property
    def rhythm_label(self) -> str:
        from .i18n import t

        if not self.is_recurring:
            return t("une fois")
        if self.repeat_until:
            return t("chaque {0}, jusqu'au {1}", self.weekdays_label, f"{self.repeat_until:%d/%m/%Y}")
        return t("chaque {0}", self.weekdays_label)


class DayOff(Base):
    """Jour(s) sans travail decide(s) a l'avance (3.8.5).

    kind : « conge » (mes conges), « ferie » (jour ferie), « fermeture »
    (fermeture du bureau, typiquement en fin d'annee). Les trois ont le meme
    effet -- capacite nulle -- mais se lisent differemment a l'ecran et dans
    le recap. `yearly` : la meme periode revient chaque annee (1er mai,
    25 decembre...) ; les feries a date mobile se saisissent annee par annee.
    """

    __tablename__ = "days_off"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind = Column(String(16), default="conge", nullable=False)
    start = Column(Date, nullable=False)
    end = Column(Date, nullable=False)
    label = Column(String(80), default="", nullable=False)
    yearly = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    user = relationship("User", back_populates="days_off")

    KINDS = ("conge", "ferie", "fermeture")

    def couvre(self, day) -> bool:
        if not self.yearly:
            return self.start <= day <= self.end
        # Meme mois/jour chaque annee. Une periode qui enjambe le 1er janvier
        # (24/12 -> 02/01) se lit des deux cotes.
        debut, fin = (self.start.month, self.start.day), (self.end.month, self.end.day)
        md = (day.month, day.day)
        if debut <= fin:
            return debut <= md <= fin
        return md >= debut or md <= fin

    @property
    def nb_jours(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def titre(self) -> str:
        """Le libelle saisi, sinon le type (« Conge », « Jour ferie »...)."""
        from .i18n import t
        if self.label:
            return self.label
        return {"conge": t("Conge"), "ferie": t("Jour ferie"),
                "fermeture": t("Bureau ferme")}.get(self.kind, t("Conge"))


class ActivitySkip(Base):
    """Occurrence annulee d'une activite recurrente.

    La semaine ou il n'y a pas de volley, on saute la seance sans casser la
    serie. Stocker les exceptions plutot que de materialiser les occurrences
    en base garde une seule ligne par activite, et une regle qui reste
    modifiable apres coup : changer l'heure du volley corrige toutes les
    seances a venir d'un seul coup.
    """

    __tablename__ = "activity_skips"
    __table_args__ = (
        UniqueConstraint("activity_id", "day", name="uq_activity_skip_day"),
    )

    id = Column(Integer, primary_key=True)
    activity_id = Column(
        ForeignKey("activities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day = Column(Date, nullable=False)

    activity = relationship("Activity", back_populates="skips")


ANNONCE_PUBLIEE = "published"
ANNONCE_IGNOREE = "skipped"
ANNONCE_RETIREE = "retired"


class Announcement(Base):
    """Annonce de nouveautes, redigee par l'administrateur apres une mise a jour.

    Trois etats :
      - published : montree une fois a chaque compte, a sa prochaine visite ;
      - skipped   : versions traitees sans rien annoncer (simples correctifs).
                    La ligne existe pour que le panneau ne les repropose pas ;
      - retired   : publiee puis retiree ; plus personne ne la voit.

    `version` est la plus recente version du journal couverte par l'annonce :
    le panneau propose ensuite uniquement les versions posterieures.
    Les points sont stockes en JSON (liste de textes) : ils ne sont jamais
    interroges un par un, seulement affiches.
    """

    __tablename__ = "announcements"

    id = Column(Integer, primary_key=True)
    version = Column(String(32), nullable=False)
    title = Column(String(200), nullable=False, default="")
    items_json = Column(Text, nullable=False, default="[]")
    status = Column(String(16), nullable=False, default=ANNONCE_PUBLIEE)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # 2.8 -- « message a tous » de l'administrateur (kind=message, version
    # = "message") : version anglaise facultative pour les comptes en anglais,
    # bouton vers le formulaire de retour, et nombre de mails envoyes (0 =
    # bandeau seulement).
    kind = Column(String(16), nullable=False, default="version")
    title_en = Column(String(200), nullable=False, default="")
    items_en_json = Column(Text, nullable=False, default="[]")
    feedback_link = Column(Boolean, nullable=False, default=False)
    banner = Column(Boolean, nullable=False, default=True)
    mailed_count = Column(Integer, nullable=False, default=0)

    @property
    def items(self) -> list[str]:
        import json
        try:
            valeur = json.loads(self.items_json or "[]")
        except ValueError:
            return []
        return [str(x) for x in valeur if str(x).strip()] if isinstance(valeur, list) else []

    @property
    def items_en(self) -> list[str]:
        import json
        try:
            valeur = json.loads(self.items_en_json or "[]")
        except ValueError:
            return []
        return [str(x) for x in valeur if str(x).strip()] if isinstance(valeur, list) else []



# Etats d'une demande d'acces (voir candidatures.py).
DEMANDE_NON_CONFIRMEE = "unconfirmed"   # formulaire envoye, adresse pas encore prouvee
DEMANDE_EN_ATTENTE = "pending"           # adresse confirmee, a traiter par l'administrateur
DEMANDE_ACCEPTEE = "accepted"            # invitation envoyee, compte pas encore cree
DEMANDE_REFUSEE = "refused"


class AccessRequest(Base):
    """Demande d'acces a l'instance (mode REGISTRATION_MODE=candidature).

    Sert aussi aux invitations directes de l'administrateur (kind=invitation,
    creees deja acceptees). Une demande n'est jamais un compte : le compte
    n'existe qu'une fois l'invitation ouverte et le mot de passe choisi, et
    la demande est alors effacee. Aucune adresse IP n'est gardee.

    `nonce` change a chaque envoi d'invitation : un renvoi ou une annulation
    rend caducs les liens envoyes avant.
    """

    __tablename__ = "access_requests"

    id = Column(Integer, primary_key=True)
    kind = Column(String(16), nullable=False, default="candidature")
    email = Column(String(255), nullable=False, index=True)
    name = Column(String(80), nullable=False, default="")
    activity = Column(String(40), nullable=False, default="")
    activity_other = Column(String(80), nullable=False, default="")
    usage_text = Column(Text, nullable=False, default="")
    current_tool = Column(String(40), nullable=False, default="")
    source = Column(String(40), nullable=False, default="")
    referrer = Column(String(120), nullable=False, default="")
    feedback_ok = Column(Boolean, nullable=False, default=False)
    lang = Column(String(2), nullable=False, default="fr")
    status = Column(String(16), nullable=False, default=DEMANDE_NON_CONFIRMEE)
    nonce = Column(String(32), nullable=False, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    confirmed_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    invited_at = Column(DateTime, nullable=True)
    # Note privee de l'administrateur, effacee avec la demande.
    admin_note = Column(Text, nullable=False, default="")
    # Dernier rappel « demande en attente » envoye a l'administrateur.
    reminded_at = Column(DateTime, nullable=True)


class UserIdentity(Base):
    """3.6 -- Un compte externe (Google) relie a un compte Taskflow.

    `subject` est l'identifiant stable et unique que le fournisseur donne au
    compte (claim « sub ») : c'est lui qui identifie la personne, jamais
    l'adresse, qui peut changer chez le fournisseur. L'adresse n'est gardee
    que pour l'afficher dans Reglages. Aucun jeton d'acces n'est conserve :
    Taskflow ne lit rien chez Google, il verifie seulement l'identite.
    """

    __tablename__ = "user_identities"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(20), nullable=False)
    subject = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    last_used_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="identities")

    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_identity_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_identity_user_provider"),
    )


class UsageCounter(Base):
    """Compteurs anonymes par mois (2.7), sans aucun lien avec un compte :
    juste de quoi savoir si une fonction sert. Aujourd'hui : decalages du
    Planning proposes et appliques.
    """

    __tablename__ = "usage_counters"

    id = Column(Integer, primary_key=True)
    month = Column(String(7), nullable=False)      # AAAA-MM
    key = Column(String(40), nullable=False)
    value = Column(Integer, nullable=False, default=0)

    __table_args__ = (UniqueConstraint("month", "key", name="uq_usage_month_key"),)


# --- 3.0 : projets partages ------------------------------------------------
#
# Une tache de projet reste une tache ordinaire, qui appartient a la personne
# qui doit la faire (Task.user_id). Son tableau de bord, son Planning, ses
# rappels et son estimation fonctionnent donc sans rien changer, et chacun
# ne peut modifier que ses propres taches : toutes les routes /tasks/...
# restent filtrees sur le compte connecte.
#
# La seule vue commune est la page du projet, qui ne montre des taches des
# autres que l'intitule, l'echeance, la duree prevue et le statut -- jamais
# les notes, le temps passe ni les fichiers (voir projets.py).

PROJET_PROPRIETAIRE = "owner"
PROJET_MEMBRE = "member"
PROJET_INVITE = "invited"
PROJET_ACTIF = "active"


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True)
    # Le proprietaire supprime son compte : le projet disparait avec lui, les
    # taches des membres leur restent (tasks.project_id -> NULL).
    owner_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # 3.3 : symbole affiche devant les montants du budget (« € », « $ »...).
    devise = Column(String(8), nullable=False, default="€")
    # 3.5 : categorie choisie a la creation (« fete », « general »...). Elle
    # decide des modules de la page : voir app/modeles_projet.py.
    modele = Column(String(20), nullable=False, default="fete")

    owner = relationship("User")
    members = relationship(
        "ProjectMember", back_populates="project", cascade="all, delete-orphan",
        order_by="ProjectMember.id",
    )
    # 3.3 : budget. Tout part avec le projet.
    tarifs = relationship(
        "ProjectTarif", back_populates="project", cascade="all, delete-orphan",
        order_by="ProjectTarif.position, ProjectTarif.id",
    )
    groupes = relationship(
        "ProjectGroupe", back_populates="project", cascade="all, delete-orphan",
        order_by="ProjectGroupe.id",
    )
    depenses = relationship(
        "ProjectDepense", back_populates="project", cascade="all, delete-orphan",
        order_by="ProjectDepense.id",
    )


class ProjectMember(Base):
    """Un membre, ou une invitation en attente.

    L'invitation vise une ADRESSE (invited_email), pas un compte : la page
    repond la meme chose qu'un compte existe ou non a cette adresse, et
    personne ne peut s'en servir pour savoir qui est inscrit. Elle devient
    visible du compte qui porte cette adresse, y compris s'il est cree
    apres l'invitation. user_id n'est rempli qu'a l'acceptation.
    """

    __tablename__ = "project_members"

    id = Column(Integer, primary_key=True)
    project_id = Column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    invited_email = Column(String(255), nullable=False, default="", index=True)
    role = Column(String(10), nullable=False, default=PROJET_MEMBRE)
    status = Column(String(10), nullable=False, default=PROJET_INVITE)
    # Le nom que les autres membres voient. Jamais l'adresse mail : seul le
    # proprietaire la connait, puisque c'est lui qui l'a saisie.
    display_name = Column(String(40), nullable=False, default="")
    invited_at = Column(DateTime, default=datetime.now, nullable=False)
    joined_at = Column(DateTime, nullable=True)

    project = relationship("Project", back_populates="members")
    user = relationship("User")


# --- 3.3 : budget d'un projet (billetterie et depenses) ----------------------
#
# Tous les montants sont des entiers en CENTIMES (1 300 € = 130000) : pas
# d'arrondi flottant sur des sommes d'argent. L'affichage est dans budget.py.
#
# Donnees de personnes sans compte : un groupe porte un NOM libre (« Famille
# Dupont ») et des NOMBRES de personnes par tarif, pas la liste des invites.
# Moins de donnees personnelles sur le serveur (voir page confidentialite).


class ProjectTarif(Base):
    __tablename__ = "project_tarifs"

    id = Column(Integer, primary_key=True)
    project_id = Column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(60), nullable=False)
    prix = Column(Integer, nullable=False, default=0)       # centimes
    position = Column(Integer, nullable=False, default=0)

    project = relationship("Project", back_populates="tarifs")


class ProjectGroupe(Base):
    __tablename__ = "project_groupes"

    id = Column(Integer, primary_key=True)
    project_id = Column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(80), nullable=False)
    # Qui encaisse : un membre du projet, sinon un nom libre (quelqu'un qui
    # n'a pas de compte). Un membre qui part : son nom reste en texte.
    responsable_id = Column(
        ForeignKey("project_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    responsable_nom = Column(String(40), nullable=False, default="")
    note = Column(Text, nullable=False, default="")
    # Tache « Encaisser le reste » creee depuis la fiche du groupe : terminee
    # toute seule quand le groupe a tout paye.
    tache_id = Column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    project = relationship("Project", back_populates="groupes")
    responsable = relationship("ProjectMember")
    quantites = relationship(
        "ProjectGroupeQuantite", back_populates="groupe", cascade="all, delete-orphan"
    )
    paiements = relationship(
        "ProjectPaiement", back_populates="groupe", cascade="all, delete-orphan",
        order_by="ProjectPaiement.recu_le, ProjectPaiement.id",
    )


class ProjectGroupeQuantite(Base):
    __tablename__ = "project_groupe_quantites"
    __table_args__ = (UniqueConstraint("groupe_id", "tarif_id"),)

    id = Column(Integer, primary_key=True)
    groupe_id = Column(
        ForeignKey("project_groupes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tarif_id = Column(
        ForeignKey("project_tarifs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantite = Column(Integer, nullable=False, default=0)

    groupe = relationship("ProjectGroupe", back_populates="quantites")
    tarif = relationship("ProjectTarif")


class ProjectPaiement(Base):
    __tablename__ = "project_paiements"

    id = Column(Integer, primary_key=True)
    groupe_id = Column(
        ForeignKey("project_groupes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    montant = Column(Integer, nullable=False)               # centimes
    recu_le = Column(Date, nullable=False)
    moyen = Column(String(30), nullable=False, default="")  # especes, carte...
    note = Column(String(200), nullable=False, default="")
    # Qui l'a saisi : le nom au moment de la saisie (le membre peut partir).
    saisi_par = Column(String(40), nullable=False, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    groupe = relationship("ProjectGroupe", back_populates="paiements")


class ProjectDepense(Base):
    __tablename__ = "project_depenses"

    id = Column(Integer, primary_key=True)
    project_id = Column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    libelle = Column(String(120), nullable=False)
    categorie = Column(String(40), nullable=False, default="")
    prevu = Column(Integer, nullable=False, default=0)       # centimes
    reel = Column(Integer, nullable=True)                    # centimes, inconnu = NULL
    payee = Column(Boolean, nullable=False, default=False)
    note = Column(String(200), nullable=False, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    project = relationship("Project", back_populates="depenses")


# --- 3.5 : User ID public -----------------------------------------------------
#
# « Thomas0326 » : un prefixe lisible tire du debut de l'adresse mail, puis
# quatre chiffres au hasard. Le prefixe n'est la que pour qu'on reconnaisse
# a qui appartient le code ; c'est le tout qui est unique. Lettres ASCII
# seulement : le code se dicte au telephone et se tape sur n'importe quel
# clavier.

USER_CODE_PREFIXE_MAX = 12


def prefixe_user_code(email: str) -> str:
    import re
    import unicodedata

    debut = (email or "").split("@", 1)[0]
    # « Émilie » -> « Emilie » : on retire les accents plutot que la lettre.
    debut = unicodedata.normalize("NFKD", debut).encode("ascii", "ignore").decode()
    morceaux = [m for m in re.split(r"[^A-Za-z]+", debut) if m]
    mot = (morceaux[0] if morceaux else "User")[:USER_CODE_PREFIXE_MAX]
    return mot[:1].upper() + mot[1:].lower()


def generer_user_code(connection, email: str) -> str:
    """Un code libre, verifie dans la base. 10 000 combinaisons par prefixe :
    si un prefixe tres courant finissait par saturer, on passe a 5 chiffres."""
    import secrets

    prefixe = prefixe_user_code(email)
    for essai in range(60):
        chiffres = 4 if essai < 40 else 5
        code = f"{prefixe}{secrets.randbelow(10 ** chiffres):0{chiffres}d}"
        pris = connection.execute(
            text("SELECT 1 FROM users WHERE lower(user_code) = :c"),
            {"c": code.lower()},
        ).first()
        if pris is None:
            return code
    raise RuntimeError("Impossible de trouver un User ID libre")


@event.listens_for(User, "before_insert")
def _poser_user_code(mapper, connection, target):
    # Toutes les facons de creer un compte (inscription, candidature
    # acceptee, invitation de l'administrateur, scripts) passent par ici.
    if not target.user_code:
        target.user_code = generer_user_code(connection, target.email)
