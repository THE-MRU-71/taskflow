import logging

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

log = logging.getLogger("taskflow.db")

connect_args = {}
if settings.database_url.startswith("sqlite"):
    # necessaire car le planificateur ecrit depuis un autre thread que le serveur web
    connect_args = {"check_same_thread": False}

engine = create_engine(settings.database_url, connect_args=connect_args, echo=False)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")  # evite les "database is locked"
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """Dependance FastAPI : ouvre une session, la ferme toujours a la fin."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Requetes a executer une seule fois, juste apres l'ajout d'une colonne.
#
# email_verified_at : les comptes qui existaient avant la verification ont
# ete crees sans elle. Les laisser a NULL les enfermerait dehors du jour au
# lendemain, alors que leurs proprietaires recoivent deja les rappels sur
# cette adresse depuis des semaines -- c'est une confirmation de fait.
# La requete ne tourne qu'au moment ou la colonne apparait : un compte cree
# ensuite, lui, devra vraiment confirmer.
AFTER_ADD = {
    ("users", "email_verified_at"):
        "UPDATE users SET email_verified_at = COALESCE(created_at, CURRENT_TIMESTAMP)",
    # Un secret different par compte (randomblob est tire ligne par ligne).
    ("users", "session_nonce"):
        "UPDATE users SET session_nonce = lower(hex(randomblob(16))) WHERE session_nonce IS NULL",
    # Les comptes d'avant la 2.7 ont deja eu l'occasion de regler leur
    # capacite : on ne leur repose pas la question.
    ("users", "last_active_at"):
        "UPDATE users SET last_active_at = last_login_at",
    ("users", "capacity_set_at"):
        "UPDATE users SET capacity_set_at = COALESCE(onboarded_at, created_at, CURRENT_TIMESTAMP)",
}


# Colonnes ajoutees apres coup. create_all() cree les tables manquantes mais
# ne touche jamais a une table existante : il faut donc les ajouter a la main
# sur une base deja en service. ALTER TABLE ADD COLUMN est la seule operation
# de schema que SQLite accepte sans reconstruire la table.
ADDED_COLUMNS = {
    "users": [
        ("reminder_every_days", "INTEGER NOT NULL DEFAULT 1"),
        ("reminder_hour", "INTEGER NOT NULL DEFAULT 8"),
        ("reminder_minute", "INTEGER NOT NULL DEFAULT 0"),
        # pas de contrainte UNIQUE ici : SQLite ne sait pas ajouter une
        # colonne unique a une table existante. L'unicite est garantie par
        # le tirage aleatoire (secrets.token_urlsafe) et par l'index que
        # create_all posera sur une base neuve.
        ("ics_token", "VARCHAR(64)"),
        ("work_days", "VARCHAR(7) NOT NULL DEFAULT '1111110'"),
        # Recap du matin. Actif par defaut, y compris sur les comptes
        # existants : c'est la fonction demandee, pas une option a decouvrir.
        # Il se coupe depuis les reglages en une case a decocher.
        ("digest_enabled", "BOOLEAN NOT NULL DEFAULT 1"),
        ("digest_hour", "INTEGER NOT NULL DEFAULT 9"),
        ("digest_minute", "INTEGER NOT NULL DEFAULT 0"),
        ("digest_sent_at", "DATETIME"),
        # Comptes anterieurs a la presentation d'accueil : NULL, donc elle
        # leur sera proposee au prochain passage sur le tableau de bord.
        ("onboarded_at", "DATETIME"),
        ("last_login_at", "DATETIME"),
        ("inactivity_warned_at", "DATETIME"),
        ("theme", "VARCHAR(10) NOT NULL DEFAULT 'auto'"),
        ("accent", "VARCHAR(7) NOT NULL DEFAULT '#2F6F62'"),
        ("email_verified_at", "DATETIME"),
        ("last_seen_announcement_id", "INTEGER"),
        ("session_version", "INTEGER NOT NULL DEFAULT 1"),
        ("lang", "VARCHAR(5) NOT NULL DEFAULT 'fr'"),
        ("session_nonce", "VARCHAR(32)"),
        # 2.7
        ("feedback_ok", "BOOLEAN NOT NULL DEFAULT 0"),
        ("feedback_asked_at", "DATETIME"),
        ("capacity_set_at", "DATETIME"),
        ("suspended_at", "DATETIME"),
        # 2.8
        ("last_active_at", "DATETIME"),
        # 3.5 : User ID public. Rempli et rendu unique par
        # _poser_user_codes (SQLite n'ajoute pas de colonne UNIQUE).
        ("user_code", "VARCHAR(20)"),
        # 3.6 : faux pour un compte cree par Google, sans mot de passe choisi.
        ("has_password", "BOOLEAN NOT NULL DEFAULT 1"),
        # 3.8.5 : conges et jours feries (la table days_off est nouvelle).
        ("pause_mails_off", "BOOLEAN NOT NULL DEFAULT 1"),
        ("notify_days_off", "BOOLEAN NOT NULL DEFAULT 1"),
    ],
    "announcements": [
        ("kind", "VARCHAR(16) NOT NULL DEFAULT 'version'"),
        ("title_en", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("items_en_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("feedback_link", "BOOLEAN NOT NULL DEFAULT 0"),
        ("banner", "BOOLEAN NOT NULL DEFAULT 1"),
        ("mailed_count", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "access_requests": [
        ("admin_note", "TEXT NOT NULL DEFAULT ''"),
        ("reminded_at", "DATETIME"),
    ],
    "tasks": [
        ("variant", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("quantity", "INTEGER NOT NULL DEFAULT 1"),
        # NULL = suivre les reglages du compte
        ("reminder_days_before", "INTEGER"),
        ("reminder_every_days", "INTEGER"),
        ("reminder_hour", "INTEGER"),
        ("reminder_minute", "INTEGER"),
        ("repeat_every_days", "INTEGER"),
        ("repeat_from", "VARCHAR(16)"),
        # 3.0 : projets partages. create_all a deja cree la table projects
        # (elle est nouvelle), la reference est donc valide ici.
        ("project_id", "INTEGER REFERENCES projects(id) ON DELETE SET NULL"),
    ],
    # 3.3 : budget des projets (les tables du budget sont nouvelles).
    "projects": [
        ("devise", "VARCHAR(8) NOT NULL DEFAULT '€'"),
        # 3.5 : modele de projet. Les projets existants avaient tous le
        # budget : ils deviennent des « fete » et ne perdent rien.
        ("modele", "VARCHAR(20) NOT NULL DEFAULT 'fete'"),
    ],
}


def _migrate() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table, columns in ADDED_COLUMNS.items():
            if table not in tables:
                continue  # create_all vient de la creer avec les bonnes colonnes
            present = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns:
                if name in present:
                    continue
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                log.info("Migration : colonne %s.%s ajoutee", table, name)
                suite = AFTER_ADD.get((table, name))
                if suite:
                    conn.exec_driver_sql(suite)
                    log.info("Migration : %s.%s initialisee", table, name)


def _seed_reference_fields() -> None:
    """Pre-remplit les champs des categories existantes, une seule fois.

    Ne tourne qu'au tout premier demarrage suivant la mise a jour, quand la
    table category_fields vient d'etre creee. Ensuite, tout se gere depuis
    les reglages.
    """
    from .models import Category, CategoryField, default_fields_for

    with SessionLocal() as db:
        for category in db.query(Category).all():
            templates = default_fields_for(category.name)
            for position, template in enumerate(templates):
                db.add(
                    CategoryField(
                        category_id=category.id,
                        label=template["label"],
                        role=template["role"],
                        options=template["options"],
                        position=position,
                    )
                )
            if templates:
                log.info(
                    "Champs de reference crees pour la categorie %s", category.name
                )
        db.commit()


def _poser_user_codes() -> None:
    """3.5 : donne un User ID aux comptes qui n'en ont pas encore (ceux
    d'avant la mise a jour), puis pose l'index unique. Ne fait rien aux
    demarrages suivants."""
    from .models import generer_user_code

    with engine.begin() as conn:
        sans = conn.exec_driver_sql(
            "SELECT id, email FROM users WHERE user_code IS NULL OR user_code = ''"
        ).all()
        for uid, email in sans:
            code = generer_user_code(conn, email)
            conn.exec_driver_sql(
                "UPDATE users SET user_code = ? WHERE id = ?", (code, uid)
            )
        if sans:
            log.info("Migration : User ID pose sur %d compte(s)", len(sans))
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_user_code ON users (user_code)"
        )


def init_db():
    from . import models  # noqa: F401  (enregistre les tables)

    existing = set(inspect(engine).get_table_names())
    fresh_install = "category_fields" not in existing

    Base.metadata.create_all(bind=engine)
    _migrate()
    _poser_user_codes()

    if fresh_install:
        _seed_reference_fields()
