import calendar as calmod
import hashlib
import logging
import mimetypes
import io
import json
import secrets
import zipfile
import re
import unicodedata
import shutil
# `time` est deja pris par datetime.time dans ce module : on importe la
# fonction seule pour eviter que l'un masque l'autre.
from time import sleep as _sleep
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from fastapi import (
    BackgroundTasks,
    HTTPException,
    Depends,
    FastAPI,
    File,
    Form,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload
from markupsafe import Markup
from starlette.middleware.sessions import SessionMiddleware

from .auth import (
    EmailNotVerified,
    NotAuthenticated,
    current_user,
    current_user_any,
    end_all_sessions,
    is_verified,
    hash_password,
    login_user,
    logout_user,
    redirect_to_login,
    session_valide,
    verify_password,
)
from .activities import busy_minutes, capacity_on, slots_between, slots_for
from .config import settings
from .csrf import CSRFMiddleware, get_token, rotate as rotate_csrf
from . import announcements
from . import designs
from . import dayview
from . import i18n
from .i18n import t, tm
from . import changelog
from . import updater
from . import deletions
from . import ratelimit
from . import verification
from . import candidatures
from . import suivi
from . import projets
from . import modeles_projet
from . import oidc_google
from . import budget
from . import assistant
from . import mailsetup
from .security import security_headers
from .db import get_db, init_db
from .digest import build_message as build_digest_message
from .digest import collect as collect_digest
from .digest import has_content as digest_has_content
from .digest import run_digests
from .estimator import estimation_bias, suggest_minutes
from .icsfeed import build_calendar
from . import quickadd
from . import importer
from .mailer import send_email
from .planner import (
    DEFAULT_HORIZON,
    build_days,
    earliest_completion,
    suggest_moves,
    totals,
)
from .models import (
    DayOff,
    ANNONCE_PUBLIEE,
    ACTIVITY_KINDS,
    ACTIVITY_REPEAT_NONE,
    ACTIVITY_REPEAT_WEEKLY,
    REPEAT_FROM_COMPLETION,
    REPEAT_FROM_DEADLINE,
    REPEAT_FROM_LABELS,
    ROLE_LABELS,
    ROLE_QUANTITY,
    ROLE_VARIANT,
    ROLES,
    STATUS_DONE,
    STATUS_DOING,
    STATUS_TODO,
    Activity,
    ActivitySkip,
    Announcement,
    Attachment,
    Category,
    Feedback,
    CategoryField,
    Subtask,
    Task,
    TaskAttribute,
    TimeEntry,
    User,
    default_fields_for,
    DEFAULT_CATEGORIES,
    AccessRequest,
    DEMANDE_ACCEPTEE,
    DEMANDE_EN_ATTENTE,
    DEMANDE_NON_CONFIRMEE,
    DEMANDE_REFUSEE,
    UserIdentity,
)
from .scheduler import run_reminders, start_scheduler, stop_scheduler
from .welcome import FEATURES, FIRST_STEPS
from .welcome import build_message as build_welcome_message
from .utils import (
    date_plausible,
    email_valide,
    une_ligne,
    DAYS_FR,
    days_short,
    day_name,
    DURATION_CHOICES,
    parse_duree,
    REMINDER_FREQUENCIES,
    duration_options,
    fmt_date,
    fmt_day,
    fmt_minutes,
    frequency_label,
    month_label,
    parse_time_of_day,
    relative_days,
    snap_minutes,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("taskflow.web")

# Couleurs d'accent proposees. Une liste fermee plutot qu'un selecteur libre :
# un accent trop clair rendrait le texte blanc des boutons illisible, et
# personne ne verifie le contraste avant de choisir un jaune fluo. Toutes
# celles-ci passent le contraste avec du blanc.
ACCENTS = [
    ("#2F6F62", "Vert sapin"),
    ("#3C5A9A", "Bleu encre"),
    ("#8A5A9B", "Violet"),
    ("#B4472F", "Terre cuite"),
    ("#1F6F7A", "Bleu canard"),
    ("#6B5B3E", "Brun"),
    ("#2D3A45", "Ardoise"),
]
THEMES = [("auto", "Comme mon systeme"), ("clair", "Clair"), ("sombre", "Sombre")]

PALETTE = ["#2F6F62", "#B4472F", "#3C5A9A", "#8A5A9B", "#B58023", "#4A7A2E", "#8C4A5F"]

# Ce que vaut la suggestion de duree, en clair. Le libelle compte autant que
# le chiffre : « 2 h » sans rien dire d'autre se lit comme une certitude.
CONFIDENCE_LABELS = {
    "tight": "regulier d'une fois sur l'autre",
    "fair": "variable, a prendre comme un ordre de grandeur",
    "loose": "tres variable, verifie avant de t'engager dessus",
    "thin": "peu de mesures, ca peut encore bouger",
}

# Nombre de lignes par page dans les listes. Au-dela, la page devient longue
# a charger et illisible au telephone.
PAGE_SIZE = 50


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


# Cles connues de tous (valeur par defaut du code, exemple du .env) : avec
# elles, n'importe qui pourrait fabriquer un cookie de session valide. Le
# service refuse de demarrer plutot que de tourner ainsi.
CLES_INTERDITES = {"", "change-moi-absolument", "remplace-moi"}
if settings.secret_key.strip() in CLES_INTERDITES:
    raise RuntimeError(
        "SECRET_KEY absente ou laissee a sa valeur d'exemple dans .env : "
        "genere-en une avec  python3 -c \"import secrets; print(secrets.token_hex(32))\""
    )

# Reglages mail enregistres depuis le navigateur (data/mail-config.json) :
# ils priment sur .env (voir app/mailsetup.py).
mailsetup.appliquer()

# Pas de documentation d'API publique (/docs, /openapi.json) : l'application
# n'a pas d'API destinee a des tiers.
app = FastAPI(title="Taskflow", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

# L'ordre compte : le dernier middleware ajoute est le plus externe. On veut
# SessionMiddleware autour de CSRFMiddleware, pour que la session soit deja
# dechiffree quand le jeton est verifie.
app.add_middleware(CSRFMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="taskflow_session",
    same_site="lax",
    max_age=60 * 60 * 24 * 14,  # 14 jours
    # Le cookie n'est plus envoye en clair des que le service est derriere
    # HTTPS. Reglable, car en HTTP sur le reseau local il empecherait toute
    # connexion : le navigateur refuserait simplement de poser le cookie.
    https_only=getattr(settings, "secure_cookies", False),
)
@app.middleware("http")
async def no_cache_html(request: Request, call_next):
    """Interdit la mise en cache des pages HTML par les intermediaires.

    Chaque page porte un jeton CSRF lie a la session de son visiteur. Si un
    cache -- Cloudflare, un reverse proxy, le navigateur -- garde cette page
    et la ressert a quelqu'un d'autre, ce dernier recoit le jeton d'un
    inconnu, et sa validation echoue avec « formulaire expire ou invalide ».
    Pire : le `Set-Cookie` disparait souvent au passage, et la session n'est
    jamais creee.

    Le symptome est traitre parce qu'il epargne les habitues : leur cookie
    existe deja. Seuls les nouveaux arrivants restent bloques dehors, et
    c'est precisement l'inscription et la connexion qui cassent.

    Les fichiers statiques ne sont pas concernes : ils sont identiques pour
    tout le monde, et leur mise en cache est souhaitable.
    """
    reponse = await call_next(request)
    type_contenu = reponse.headers.get("content-type", "")
    if type_contenu.startswith("text/html"):
        reponse.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        reponse.headers["Pragma"] = "no-cache"
    return reponse


# En-tetes de securite (CSP, HSTS, anti-cadre...). Ajoute en dernier, donc
# le plus externe : il couvre aussi les refus du CSRF et les redirections.
app.middleware("http")(security_headers)


@app.middleware("http")
async def choose_language(request: Request, call_next):
    """Langue de la requete : le cookie tf_lang (choix explicite, ou celui du
    compte, pose a la connexion), sinon la langue annoncee par le navigateur.

    Le cookie plutot que la base : la page de connexion et les pages
    publiques n'ont pas de compte, et lire la base a chaque requete pour un
    reglage aussi stable serait du gaspillage.
    """
    choix = request.cookies.get(i18n.COOKIE)
    lang = i18n.valide(choix) if choix else i18n.depuis_navigateur(request.headers.get("accept-language"))
    jeton = i18n.utiliser(lang)
    try:
        reponse = await call_next(request)
    finally:
        i18n._courante.reset(jeton)
    reponse.headers["Content-Language"] = lang
    return reponse


def set_lang_cookie(reponse, lang: str) -> None:
    reponse.set_cookie(
        i18n.COOKIE, i18n.valide(lang), max_age=365 * 24 * 3600,
        samesite="lax", secure=bool(getattr(settings, "secure_cookies", False)),
        httponly=True,
    )


app.mount("/static", StaticFiles(directory="app/static"), name="static")

templates = Jinja2Templates(directory="app/templates")


# Empreinte du contenu de chaque fichier statique, calculee une fois au
# demarrage. Elle est ajoutee a l'adresse (/static/style.css?v=3f9a1c2b) :
# des que le fichier change, l'adresse change, et Cloudflare comme le
# navigateur sont obliges de le recharger. Sans elle, une mise a jour
# livrait le nouveau HTML avec l'ANCIENNE feuille de style, gardee en cache
# pour une adresse qui ne changeait jamais -- la page s'affichait a moitie
# cassee jusqu'a expiration du cache.
_EMPREINTES: dict[str, str] = {}


def asset(chemin: str) -> str:
    chemin = chemin.lstrip("/")
    if chemin not in _EMPREINTES:
        fichier = Path("app/static") / chemin
        try:
            _EMPREINTES[chemin] = hashlib.sha256(fichier.read_bytes()).hexdigest()[:10]
        except OSError:
            # Fichier absent : l'adresse nue, qui repondra 404 comme avant.
            _EMPREINTES[chemin] = ""
    v = _EMPREINTES[chemin]
    return f"/static/{chemin}?v={v}" if v else f"/static/{chemin}"


templates.env.globals["asset"] = asset
# Valeurs de partage, identiques sur toutes les pages : les declarer une fois
# en global evite de les passer dans chacun des appels TemplateResponse, ou
# l'oubli serait la regle plutot que l'exception.
templates.env.globals["share_image"] = f"{settings.base_url.rstrip('/')}/static/icon-512.png"
templates.env.globals["share_url"] = f"{settings.base_url.rstrip('/')}/"
templates.env.filters["minutes"] = fmt_minutes
# 3.3 : montants du budget, en centimes -> « € 1 300 » dans la langue de la page.
templates.env.filters["argent"] = lambda cents, devise="": budget.montant(cents, devise)
templates.env.filters["saisie"] = budget.saisie
# « v2.1 », y compris pour un ancien numero date enregistre en base.
templates.env.filters["version"] = changelog.affiche
templates.env.filters["dt"] = fmt_date
templates.env.filters["rel"] = relative_days
templates.env.filters["day"] = fmt_day
templates.env.filters["total"] = lambda tasks: sum((t.estimated_minutes or 0) for t in tasks)
templates.env.filters["snap"] = snap_minutes
class _JoursCourts:
    """days_fr[i] dans les gabarits : abreviation du jour dans la langue
    courante (lun / Mon). Garde le nom historique pour ne pas toucher aux
    gabarits qui l'utilisent."""

    def __getitem__(self, i):
        return days_short()[i]


templates.env.globals["days_fr"] = _JoursCourts()
templates.env.globals["_"] = i18n._
templates.env.globals["_l"] = i18n.libelle
templates.env.globals["textes_js"] = i18n.textes_js
templates.env.globals["langue"] = i18n.langue
# open / candidature / closed : decide du lien sous le formulaire de connexion.
templates.env.globals["mode_inscription"] = candidatures.mode
# « 2026-10 » -> « octobre 2026 » / « October 2026 », dans la langue courante.
from .utils import month_name as _month_name  # noqa: E402
templates.env.globals["nom_mois"] = lambda cle: f"{_month_name(int(cle[5:7]))} {cle[:4]}"
templates.env.globals["day_name"] = day_name
templates.env.globals["live_refresh"] = settings.live_refresh_seconds
templates.env.globals["duration_options"] = duration_options
templates.env.globals["reminder_frequencies"] = REMINDER_FREQUENCIES
templates.env.globals["frequency_label"] = frequency_label
templates.env.globals["repeat_from_labels"] = REPEAT_FROM_LABELS
templates.env.globals["repeat_choices"] = [7, 14, 30, 90, 180, 365]
templates.env.globals["activity_kinds"] = ACTIVITY_KINDS
# 3.5 : modeles de projet (categories), pour les pages Projets.
templates.env.globals["modeles_projet"] = modeles_projet.MODELES
# 3.6 : bouton « Continuer avec Google » si GOOGLE_CLIENT_ID est rempli.
templates.env.globals["google_actif"] = lambda: settings.google_actif
templates.env.globals["google_logo"] = (Path(__file__).parent / "static" / "img" / "google-g.svg").is_file()
templates.env.globals["modele_projet"] = modeles_projet.modele
# valeur par defaut du champ date de la saisie manuelle : aujourd'hui
templates.env.globals["today_iso"] = lambda: date.today().isoformat()


def csrf_input(request: Request) -> Markup:
    """Champ cache a poser dans chaque formulaire POST."""
    return Markup(
        f'<input type="hidden" name="csrf_token" value="{get_token(request.session)}">'
    )


templates.env.globals["csrf_input"] = csrf_input


def csp_nonce(request: Request) -> str:
    """Jeton a poser sur chaque bloc <script> inline : <script nonce="...">.

    Sans lui, la politique CSP bloque le script. Vide si la page est rendue
    hors du middleware (ce qui n'arrive qu'en test).
    """
    return getattr(request.state, "csp_nonce", "")


templates.env.globals["csp_nonce"] = csp_nonce
# Bandeau « du nouveau » : calcule par le gabarit commun, pour qu'il
# apparaisse quelle que soit la page ou la personne arrive, sans qu'aucune
# route ait a y penser.
templates.env.globals["annonce_pour"] = announcements.pour_affichage
templates.env.globals["is_admin"] = announcements.is_admin
# 3.4 : bouton de l'assistant IA (administrateur seul, si active dans .env).
templates.env.globals["assistant_actif"] = assistant.actif
templates.env.globals["csrf_token"] = lambda request: get_token(request.session)
# 3.1 : habillage a l'essai du compte administrateur (voir app/designs.py).
templates.env.globals["design_pour"] = designs.pour
templates.env.globals["design_theme"] = designs.theme


@app.exception_handler(NotAuthenticated)
async def _auth_redirect(request: Request, exc: NotAuthenticated):
    return redirect_to_login()


@app.exception_handler(EmailNotVerified)
async def _verify_redirect(request: Request, exc: EmailNotVerified):
    return RedirectResponse("/verify-pending", status_code=303)


# ---------------------------------------------------------------- helpers


def paginate(page: int | None, total: int) -> dict:
    """Bornes d'une page et de quoi dessiner la navigation.

    La page demandee est ramenee dans l'intervalle valide plutot que refusee :
    une adresse copiee-collee avec `?page=99` doit afficher la derniere page,
    pas une erreur.
    """
    pages = max(1, -(-total // PAGE_SIZE))     # division entiere arrondie au superieur
    current = min(max(page or 1, 1), pages)
    return {
        "page": current,
        "pages": pages,
        "total": total,
        "offset": (current - 1) * PAGE_SIZE,
        "size": PAGE_SIZE,
        "first": 0 if total == 0 else (current - 1) * PAGE_SIZE + 1,
        "last": min(current * PAGE_SIZE, total),
    }


def search_filter(model, columns: list, needle: str):
    """Condition « au moins une de ces colonnes contient le texte ».

    LIKE et non FTS5 : le module de recherche plein texte de SQLite depend de
    la facon dont il a ete compile, et n'est donc pas garanti sur un Debian
    de base. Sur quelques milliers de lignes, la difference ne se voit pas.
    """
    pattern = f"%{needle}%"
    return [column.ilike(pattern) for column in columns]


def parse_deadline(raw: str | None) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            # Annee hors 2000-2100 refusee : les calculs de date des rappels
            # doivent toujours pouvoir se faire.
            return date_plausible(datetime.strptime(raw, fmt))
        except ValueError:
            continue
    return None


def parse_int(raw: str | None) -> int | None:
    try:
        value = int(str(raw).strip())
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None


def parse_decimal(raw: str | None) -> float | None:
    """Lit un nombre decimal en acceptant la virgule française."""
    try:
        value = float(str(raw).strip().replace(",", "."))
        return round(value, 2) if value > 0 else None
    except (TypeError, ValueError):
        return None


def normalize_options(raw: str) -> str:
    """Nettoie la liste d'options : une par ligne, sans doublon ni ligne vide.

    On accepte aussi les virgules, parce que c'est ce qu'on tape naturellement.
    """
    text = (raw or "").replace(",", "\n")
    seen: set[str] = set()
    kept: list[str] = []
    for line in text.splitlines():
        value = line.strip()
        if not value or value.lower() in seen:
            continue
        seen.add(value.lower())
        kept.append(value[:80])
    return "\n".join(kept)


def seed_category_fields(category: Category) -> None:
    """Applique le modele de champs correspondant au nom de la categorie.

    Les modeles vivent dans `DEFAULT_FIELDS` (app/models.py) et se declenchent
    sur un mot contenu dans le nom : « Perso » recoit un type de projet. Un
    nom sans correspondance ne recoit rien et se configure a la main dans les
    reglages -- c'est le cas general, et le comportement voulu sur une
    instance partagee ou chacun a son metier.
    """
    for position, template in enumerate(default_fields_for(category.name)):
        category.fields.append(
            CategoryField(
                label=template["label"],
                role=template["role"],
                options=template["options"],
                position=position,
            )
        )


def apply_repeat_settings(task: Task, form) -> None:
    """Lit le bloc « Recurrence » du formulaire."""
    raw = (form.get("repeat_every_days") or "").strip()
    if raw == "custom":
        raw = form.get("repeat_every_days_custom") or ""
    every = parse_int(raw)
    task.repeat_every_days = min(every, 3650) if every else None

    depuis = form.get("repeat_from") or REPEAT_FROM_DEADLINE
    task.repeat_from = (
        depuis if depuis in (REPEAT_FROM_DEADLINE, REPEAT_FROM_COMPLETION)
        else REPEAT_FROM_DEADLINE
    )


# Empreinte bcrypt d'un mot de passe aleatoire, calculee une fois : sert a
# la verification « a blanc » quand l'adresse saisie n'existe pas.
_HASH_FACTICE = hash_password(secrets.token_urlsafe(16))


def safe_redirect(chemin: str, defaut: str = "/tasks") -> str:
    """N'accepte qu'une adresse interne a l'application.

    Ces champs `redirect_to` voyagent dans des formulaires : leur valeur vient
    du navigateur, donc potentiellement de n'importe ou. Renvoyer un visiteur
    vers « https://ailleurs » parce qu'un champ cache le demandait est la
    definition d'une redirection ouverte -- de quoi fabriquer un lien
    d'hameconnage qui part vraiment de ton domaine.

    Un chemin commencant par « // » est rejete aussi : le navigateur le lit
    comme un autre site, pas comme une page locale.
    """
    chemin = (chemin or "").strip()
    # Antislash et caracteres de controle refuses aussi : certains
    # navigateurs lisent « /\\site » ou « /<tab>/site » comme « //site ».
    if (chemin.startswith("/") and not chemin.startswith("//")
            and "\\" not in chemin and all(c.isprintable() for c in chemin)):
        return chemin
    return defaut


def _owned_task(db: Session, user: User, task_id: int | None) -> Task | None:
    """Tache appartenant a ce compte, ou None. Barriere anti-fuite entre comptes."""
    if not task_id:
        return None
    return db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()


def apply_reminder_settings(task: Task, form) -> None:
    """Lit le bloc « Rappels » du formulaire de tache.

    Mode « default » : on remet tout a NULL, la tache suit le compte.
    Mode « custom »  : chaque champ laisse vide retombe aussi sur le compte,
    ce qui permet de ne personnaliser que l'heure, par exemple.
    """
    if (form.get("reminder_mode") or "default") != "custom":
        task.reminder_days_before = None
        task.reminder_every_days = None
        task.reminder_hour = None
        task.reminder_minute = None
        return

    days_before = (form.get("reminder_days_before") or "").strip()
    # 0 est un reglage valide (le jour meme), parse_int refuse les valeurs
    # <= 0 : on traite ce cas separement
    if days_before == "0":
        task.reminder_days_before = 0
    else:
        days = parse_int(days_before)
        task.reminder_days_before = min(days, 365) if days else None

    frequency = (form.get("reminder_every_days") or "").strip()
    if frequency == "custom":
        frequency = form.get("reminder_every_days_custom") or ""
    frequency = parse_int(frequency)
    task.reminder_every_days = min(frequency, 90) if frequency else None

    hour = (form.get("reminder_time") or "").strip()
    if hour:
        task.reminder_hour, task.reminder_minute = parse_time_of_day(hour)
    else:
        task.reminder_hour = None
        task.reminder_minute = None


def duration_from_form(form, name: str) -> int | None:
    """Lit une duree choisie dans une liste de paliers.

    La liste envoie soit un palier ("90"), soit le marqueur "custom" ; dans
    ce cas la vraie valeur se trouve dans le champ nombre associe.
    """
    raw = (form.get(name) or "").strip()
    if raw == "custom":
        raw = (form.get(f"{name}_custom") or "").strip()
    # 3.8.4 : la duree estimee est un champ libre (« 1h30 », « 45min »...).
    # Un nombre seul reste des minutes : les anciens envois marchent encore.
    return parse_duree(raw)


def category_fields_payload(db: Session, user: User) -> dict:
    """Definition des champs de chaque categorie, serialisee pour le formulaire.

    Le formulaire de tache est une page statique : on lui donne d'un coup la
    definition de TOUTES les categories, et le navigateur affiche celle qui
    correspond a la categorie choisie. Zero aller-retour au changement.
    """
    rows = (
        db.execute(
            select(CategoryField)
            .join(Category, Category.id == CategoryField.category_id)
            .where(Category.user_id == user.id)
            .order_by(CategoryField.position, CategoryField.id)
        )
        .scalars()
        .all()
    )
    payload: dict[str, list[dict]] = {}
    for field in rows:
        payload.setdefault(str(field.category_id), []).append(
            {
                "id": field.id,
                "label": field.label,
                "role": field.role,
                "choices": field.choices,
            }
        )
    return payload


def apply_attributes(db: Session, task: Task, category: Category | None, form) -> None:
    """Enregistre les valeurs des champs propres a la categorie.

    Les champs arrivent sous la forme attr_<id> (liste deroulante) et
    attr_<id>_other (saisie libre quand on a choisi « Autre »). Une valeur
    saisie a la main est ajoutee aux options de la categorie, de sorte que la
    liste s'enrichit toute seule au fil de l'utilisation.

    Les lignes existantes sont modifiees SUR PLACE, jamais supprimees puis
    recreees : dans un meme envoi, SQLAlchemy execute les INSERT avant les
    DELETE, et la nouvelle ligne heurterait l'ancienne sur la contrainte
    d'unicite (task_id, field_id).
    """
    existing = {a.field_id: a for a in task.attributes}
    task.variant = ""
    task.quantity = 1
    filled: set[int] = set()

    if category is not None:
        for field in category.fields:
            raw = (form.get(f"attr_{field.id}") or "").strip()
            if raw == "__other__":
                raw = (form.get(f"attr_{field.id}_other") or "").strip()
                if raw:
                    field.add_choice(raw)
            if not raw:
                continue

            filled.add(field.id)
            if field.id in existing:
                existing[field.id].value = raw[:200]
            else:
                task.attributes.append(
                    TaskAttribute(field_id=field.id, value=raw[:200])
                )

            if field.role == ROLE_VARIANT and not task.variant:
                task.variant = raw[:80]
            elif field.role == ROLE_QUANTITY:
                task.quantity = max(parse_int(raw) or 1, 1)

    # champs vides, ou appartenant a la categorie precedente si elle a change
    for field_id, attribute in existing.items():
        if field_id not in filled:
            task.attributes.remove(attribute)


def task_attribute_values(task: Task | None) -> dict:
    """{field_id: valeur} pour reafficher un formulaire de modification."""
    if task is None:
        return {}
    return {str(a.field_id): a.value for a in task.attributes}


def get_or_create_category(
    db: Session, user: User, category_id: str | None, new_name: str | None
) -> Category | None:
    name = (new_name or "").strip()
    if name:
        existing = db.execute(
            select(Category).where(
                Category.user_id == user.id, func.lower(Category.name) == name.lower()
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        count = db.execute(
            select(func.count(Category.id)).where(Category.user_id == user.id)
        ).scalar_one()
        category = Category(
            user_id=user.id, name=name, color=PALETTE[count % len(PALETTE)]
        )
        seed_category_fields(category)
        db.add(category)
        db.flush()
        return category

    cid = parse_int(category_id)
    if cid:
        return db.execute(
            select(Category).where(Category.id == cid, Category.user_id == user.id)
        ).scalar_one_or_none()
    return None


def flash(request: Request, message: str, kind: str = "ok", link: str | None = None) -> None:
    """Message affiche une seule fois sur la page suivante.

    `link` : adresse interne proposee a cote du message (« Modifier »).
    """
    request.session["flash"] = {"message": message, "kind": kind}
    if link and link.startswith("/") and not link.startswith("//"):
        request.session["flash"]["link"] = link


def pop_flash(request: Request) -> dict | None:
    return request.session.pop("flash", None)


def user_categories(db: Session, user: User) -> list[Category]:
    return list(
        db.execute(
            select(Category)
            .options(selectinload(Category.fields))
            .where(Category.user_id == user.id)
            .order_by(Category.name)
        ).scalars()
    )



def ordre_taches():
    """Ordre d'affichage des taches d'une meme journee (3.6.1).

    D'abord l'echeance. A echeance identique (meme jour, meme heure), la
    priorite haute passe devant (1 = haute), puis la plus longue -- c'est
    celle qu'il faut commencer en premier --, puis l'ordre de creation pour
    que l'affichage ne change pas d'une page a l'autre.
    """
    return (Task.deadline, Task.priority, Task.estimated_minutes.desc(), Task.id)


def user_activities(db: Session, user: User) -> list[Activity]:
    return list(
        db.execute(
            select(Activity)
            .options(selectinload(Activity.skips))
            .where(Activity.user_id == user.id)
            .order_by(Activity.start_at)
        )
        .unique()
        .scalars()
    )


def _owned_activity(db: Session, user: User, activity_id: int) -> Activity | None:
    activity = db.get(Activity, activity_id)
    if activity is None or activity.user_id != user.id:
        return None
    return activity


def day_busy(db: Session, user: User, start: date, end: date) -> dict:
    """{date: minutes bloquees par les activites} sur la plage demandee.

    Point d'entree unique de la deduction de capacite. Toutes les vues qui
    affichent une charge passent par ici : le tableau de bord, le calendrier,
    le planning et le calendrier. Un seul endroit ou se tromper.
    """
    return busy_minutes(user_activities(db, user), start, end)


def day_load(db: Session, user: User, start: date, days: int) -> list[dict]:
    """Charge de travail estimee par jour, pour la barre de saturation.

    Chaque jour transporte aussi ses taches : la barre du tableau de bord est
    cliquable, elle doit pouvoir afficher un nom et pointer quelque part.
    """
    end = start + timedelta(days=days)
    rows = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(
                Task.user_id == user.id,
                Task.status != STATUS_DONE,
                Task.deadline.is_not(None),
                Task.deadline >= datetime.combine(start, datetime.min.time()),
                Task.deadline < datetime.combine(end, datetime.min.time()),
            )
            .order_by(Task.deadline)
        )
        .scalars()
        .all()
    )
    buckets: dict[date, list[Task]] = {}
    for task in rows:
        buckets.setdefault(task.deadline.date(), []).append(task)

    # La capacite n'est plus une constante : elle varie d'un jour a l'autre
    # selon ce que les activites bloquent. Un mardi avec 1h30 de volley
    # n'offre pas les memes 6 h qu'un lundi vide.
    activites = user_activities(db, user)
    occupe = busy_minutes(activites, start, start + timedelta(days=days - 1))
    creneaux = slots_between(activites, start, start + timedelta(days=days - 1))

    result = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        tasks = buckets.get(current, [])
        minutes = sum(t.estimated_minutes or 0 for t in tasks)
        capacity = capacity_on(user, current, occupe)
        result.append(
            {
                "date": current,
                "minutes": minutes,
                # Une journee sans capacite (repos, ou entierement mangee par
                # les activites) sur laquelle il reste du travail est pleine
                # a 100 % : la barre doit alerter, pas afficher une division
                # par zero.
                "ratio": min(minutes / capacity, 1.0) if capacity else (1.0 if minutes else 0.0),
                "over": minutes > capacity,
                "capacity": capacity,
                "busy": occupe.get(current, 0),
                "activities": creneaux.get(current, []),
                "off": user.jour_off(current),
                "tasks": tasks,
                # une seule tache : on pointe droit sur sa fiche.
                # plusieurs : on passe par la liste filtree sur ce jour.
                "url": (
                    f"/tasks/{tasks[0].id}/edit"
                    if len(tasks) == 1
                    else f"/tasks?status=open&day={current:%Y-%m-%d}"
                ),
            }
        )
    return result


# ---------------------------------------------------------------- auth


def _vers_configuration_mails():
    """Premier lancement : configurer les mails avant le premier compte."""
    if mailsetup.a_proposer(candidatures._aucun_compte()):
        return RedirectResponse("/configuration/mails", status_code=303)
    return None


@app.get("/login")
def login_form(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse("/", status_code=303)
    if (detour := _vers_configuration_mails()) is not None:
        return detour
    return templates.TemplateResponse(
        request, "login.html",
        {"mode": "login", "allow_registration": settings.allow_registration},
    )


def _login_error(request: Request, message: str, status: int):
    return templates.TemplateResponse(
        request, "login.html",
        {
            "mode": "login",
            "allow_registration": settings.allow_registration,
            "error": message,
        },
        status_code=status,
    )


@app.post("/login")
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    email = email.strip().lower()
    ip = ratelimit.ip_key(request)

    # Le blocage est verifie AVANT le mot de passe : un compte verrouille
    # repond pareil, que le mot de passe soit juste ou non. Sinon, le
    # message d'erreur lui-meme dirait a l'attaquant quand il a trouve.
    attente = max(ratelimit.bloque("login_email", email),
                  ratelimit.bloque("login_ip", ip))
    if attente:
        log.warning("Connexion refusee : limite de tentatives atteinte")
        return _login_error(request, ratelimit.message(attente), 429)

    # Toute tentative compte pour l'adresse IP ; seuls les echecs comptent
    # pour le compte vise (voir ratelimit.LIMITES).
    ratelimit.compter("login_ip", ip)

    user = db.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()
    # Meme cout que l'adresse existe ou non : sans cette verification « a
    # blanc », la reponse arriverait plus vite pour une adresse inconnue, ce
    # qui permettrait de deviner qui est inscrit.
    if not user:
        verify_password(password, _HASH_FACTICE)
    if not user or not verify_password(password, user.password_hash):
        ratelimit.compter("login_email", email)
        return _login_error(request, t("Adresse ou mot de passe incorrect."), 401)

    ratelimit.effacer("login_email", email)
    return _entrer(request, db, user)


def _entrer(request: Request, db: Session, user: User):
    """Fin commune des connexions (mot de passe, Google, 3.6) : compte
    suspendu, date de connexion, langue, session."""
    # Compte suspendu par l'administrateur : le mot de passe est juste, mais
    # on n'ouvre pas. Le message n'apparait qu'apres un mot de passe correct,
    # il n'apprend donc rien a quelqu'un qui essaie des adresses.
    if user.suspended_at is not None:
        contact = (settings.legal_contact or settings.admin_email).strip()
        return _login_error(request, t("Ce compte est suspendu. Pour en savoir plus, ecris a {0}.",
                                       contact or t("la personne qui heberge le service")), 403)
    # Date de derniere connexion : une seule, ecrasee a chaque fois. Elle
    # ne sert qu'a reperer les comptes dormants, pas a tracer les
    # habitudes : ni les adresses IP ni les pages vues ne sont gardees.
    user.last_login_at = datetime.now()
    # Revenir annule tout avertissement d'inactivite en cours.
    user.inactivity_warned_at = None
    # Langue : un choix fait sur la page de connexion (cookie) est retenu
    # pour le compte ; sinon c'est la langue du compte qui s'applique.
    if request.cookies.get(i18n.COOKIE):
        user.lang = i18n.langue()
    db.commit()

    login_user(request, user)
    reponse = RedirectResponse("/", status_code=303)
    set_lang_cookie(reponse, user.lang)
    return reponse


def _hors_inscription_libre():
    """None si l'inscription libre est ouverte, sinon la redirection a faire."""
    mode = candidatures.mode()
    if mode == "open":
        return None
    if mode == "candidature":
        return RedirectResponse("/candidature", status_code=303)
    return redirect_to_login()


@app.get("/register")
def register_form(request: Request):
    if (detour := _vers_configuration_mails()) is not None:
        return detour
    if (detour := _hors_inscription_libre()) is not None:
        return detour
    return templates.TemplateResponse(
        request, "login.html", {"mode": "register", "allow_registration": True}
    )


def notify_new_account(email: str, total: int) -> None:
    """Previent l'administrateur qu'un compte vient d'etre cree.

    Sur une instance partagee, c'est la seule trace vivante de qui s'inscrit :
    l'interface n'a pas de compte administrateur, et personne n'y voit la
    liste des comptes.

    L'adresse IP n'y figure pas. Elle n'apprenait rien d'utile -- derriere un
    tunnel, c'est celle du tunnel -- alors qu'elle constitue une donnee
    personnelle de plus, conservee dans une boite mail pour rien.
    """
    destinataire = settings.admin_email.strip()
    if not destinataire:
        return

    corps = "\n".join([
        "Un compte vient d’être créé sur Taskflow.",
        "",
        f"  Adresse : {email}",
        f"  Date    : {datetime.now().strftime('%d/%m/%Y à %H:%M')}",
        "",
        f"Comptes existants : {total}",
        "",
        "Si cette inscription n’était pas attendue, ferme les inscriptions :",
        "  nano /opt/taskflow/.env    -> REGISTRATION_MODE=closed",
        "  systemctl restart taskflow",
        "",
        "Pour supprimer ce compte :",
        "  cd /opt/taskflow",
        f"  .venv/bin/python delete_account.py {email}",
    ])
    succes, detail = send_email(
        destinataire, f"Nouveau compte Taskflow : {email}", corps
    )
    if not succes:
        log.warning("Avis d'inscription non envoye : %s", detail)


def send_welcome_later(email: str, subject: str, body: str) -> None:
    """Envoie le mail de bienvenue apres un court delai.

    Le delai laisse le temps a la personne d'arriver sur son tableau de bord
    avant que la notification ne s'affiche sur son telephone : recevoir le
    mail *pendant* qu'on remplit encore le formulaire d'inscription donne
    l'impression d'une machine qui repond avant qu'on ait fini de parler.

    Cette fonction tourne en tache de fond, apres que la reponse HTTP est
    partie : l'attente ne retarde donc jamais l'affichage de la page. C'est
    la raison d'etre de ce detour -- un `sleep` dans la route bloquerait la
    personne devant un navigateur qui tourne.
    """
    _sleep(max(0, settings.welcome_delay_seconds))
    succes, detail = send_email(email, subject, body)
    if not succes:
        log.warning("Mail de bienvenue non envoye a %s : %s", email, detail)


@app.post("/register")
def register_submit(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    if (detour := _hors_inscription_libre()) is not None:
        return detour

    ip = ratelimit.ip_key(request)
    attente = ratelimit.bloque("register_ip", ip)
    if attente:
        log.warning("Inscription refusee : limite de tentatives atteinte")
        return templates.TemplateResponse(
            request, "login.html",
            {
                "mode": "register",
                "allow_registration": True,
                "error": ratelimit.message(attente),
            },
            status_code=429,
        )
    # Chaque tentative compte, reussie ou non : c'est la creation en serie de
    # comptes qu'on veut freiner, pas seulement les erreurs.
    ratelimit.compter("register_ip", ip)

    email = email.strip().lower()
    if not email_valide(email):
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "register", "allow_registration": True,
             "error": t('Cette adresse ne semble pas valide.')},
            status_code=400,
        )
    if len(password) < 8:
        return templates.TemplateResponse(
            request, "login.html",
            {
                "mode": "register",
                "allow_registration": True,
                "error": t('Le mot de passe doit faire au moins 8 caracteres.'),
            },
            status_code=400,
        )

    # 3.9.0 : premier compte d'une instance sans serveur d'envoi (etape mail
    # passee). Le lien de confirmation ne partirait que dans les logs et
    # l'administrateur resterait bloque devant sa propre instance : ce seul
    # compte est confirme d'office. Les suivants restent soumis a la regle.
    premier_sans_smtp = candidatures._aucun_compte() and not settings.smtp_host
    user = _nouveau_compte(db, email, password, i18n.langue())
    if user is None:
        return templates.TemplateResponse(
            request, "login.html",
            {
                "mode": "register",
                "allow_registration": True,
                "error": t('Cette adresse est deja utilisee.'),
            },
            status_code=400,
        )
    return _ouvrir_compte(request, background, db, user,
                          verifiee=not settings.require_email_verification or premier_sans_smtp)


def _nouveau_compte(db: Session, email: str, password: str, lang: str,
                    feedback_ok: bool = False) -> User | None:
    """Cree le compte et ses categories de depart. None si l'adresse est prise."""
    user = User(
        email=email,
        password_hash=hash_password(password),
        daily_capacity_minutes=settings.daily_capacity_minutes,
        lang=i18n.valide(lang),
        feedback_ok=bool(feedback_ok),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None

    for name in DEFAULT_CATEGORIES[user.lang]:
        category = Category(
            user_id=user.id, name=name, color=PALETTE[len(name) % len(PALETTE)]
        )
        seed_category_fields(category)
        db.add(category)
    db.commit()
    return user


def _ouvrir_compte(request: Request, background: BackgroundTasks, db: Session,
                   user: User, verifiee: bool):
    """Suite commune a l'inscription libre et a l'invitation : mails,
    avis a l'administrateur, connexion."""
    # Le contenu des mails est prepare ici, tant que la session est ouverte :
    # la tache de fond s'execute apres la fermeture de `db` et ne peut plus
    # lire l'objet `user`. Elle ne recoit donc que du texte.
    if not verifiee:
        # Seul le lien de confirmation part maintenant. La presentation
        # attend la confirmation : l'envoyer avant, c'est ecrire a quelqu'un
        # qui n'a peut-etre jamais demande a s'inscrire.
        # Dans la langue du compte, pas celle de la page.
        with i18n.en_langue(user.lang):
            sujet, corps = verification.build_message(user.id, user.email)
        background.add_task(send_verification, user.email, sujet, corps)
    else:
        user.email_verified_at = datetime.now()
        with i18n.en_langue(user.lang):
            sujet, corps = build_welcome_message(user, settings.base_url)
        background.add_task(send_welcome_later, user.email, sujet, corps)

    total = db.execute(select(func.count()).select_from(User)).scalar_one()
    background.add_task(notify_new_account, user.email, total)

    # S'inscrire, c'est se connecter : sans cette date, la colonne serait
    # renseignee ou non selon la facon dont on est entre dans le compte.
    user.last_login_at = datetime.now()
    # Un compte neuf n'a aucune nouveaute a rattraper : pour lui, tout est
    # neuf. Il ne verra que les annonces publiees apres son inscription.
    user.last_seen_announcement_id = announcements.dernier_id(db)
    db.commit()

    login_user(request, user)
    reponse = RedirectResponse("/", status_code=303)
    set_lang_cookie(reponse, user.lang)
    return reponse


def send_verification(email: str, subject: str, body: str) -> None:
    """Envoie le lien de confirmation, sans delai.

    Contrairement a la presentation, pas d'attente ici : la personne est
    devant la page qui lui dit d'aller voir sa boite, elle attend ce mail.
    """
    succes, detail = send_email(email, subject, body)
    if not succes:
        log.warning("Lien de confirmation non envoye a %s : %s", email, detail)


@app.get("/verify-pending")
def verify_pending(request: Request, user: User = Depends(current_user_any)):
    if is_verified(user):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request, "verify_pending.html",
        {
            "email": user.email,
            "hours": settings.verify_link_hours,
            "days": settings.unverified_delete_days,
            "flash": pop_flash(request),
        },
    )


@app.post("/verify-email/resend")
def verify_resend(
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user_any),
):
    if is_verified(user):
        return RedirectResponse("/", status_code=303)

    cle = str(user.id)
    attente = ratelimit.bloque("verify_resend", cle)
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/verify-pending", status_code=303)
    ratelimit.compter("verify_resend", cle)

    # Dans la langue du compte, pas celle de la page.
    with i18n.en_langue(user.lang):
        sujet, corps = verification.build_message(user.id, user.email)
    background.add_task(send_verification, user.email, sujet, corps)
    flash(request, t('Nouveau lien envoye a {0}.', user.email))
    return RedirectResponse("/verify-pending", status_code=303)


@app.get("/verify-email/{token}")
def verify_email(
    token: str,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Ouverture du lien recu par mail.

    Aucune session n'est exigee : on ouvre souvent le mail sur son telephone
    alors qu'on s'est inscrit depuis l'ordinateur. Le jeton signe suffit a
    prouver qu'on a eu acces a la boite.

    Le lien ne connecte PAS la personne s'il est ouvert ailleurs : un lien
    transfere par erreur ne doit pas donner acces au compte.
    """
    etat, data = verification.read_token(token)
    user = db.get(User, data["uid"]) if data else None
    if user is not None and user.email != data["email"]:
        user = None

    if etat == "expire" or (etat == "ok" and user is None):
        message = (
            t("Ce lien a expire. Connecte-toi pour en recevoir un nouveau.")
            if etat == "expire"
            else t("Ce lien ne correspond plus a aucun compte. Il a peut-etre ete supprime "
                   "faute de confirmation : tu peux t'inscrire a nouveau.")
        )
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "login", "allow_registration": settings.allow_registration,
             "error": message},
            status_code=400,
        )
    if etat != "ok":
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "login", "allow_registration": settings.allow_registration,
             "error": t('Lien de confirmation invalide.')},
            status_code=400,
        )

    premiere_fois = user.email_verified_at is None
    if premiere_fois:
        user.email_verified_at = datetime.now()
        db.commit()
        log.info("Adresse confirmee : %s", user.email)
        sujet, corps = build_welcome_message(user, settings.base_url)
        background.add_task(send_welcome_later, user.email, sujet, corps)

    # Meme navigateur que l'inscription : on entre directement. Pas de
    # message flash -- le tableau de bord ne les affiche pas, et un compte
    # neuf part de toute facon sur la page d'accueil, qui tient lieu de
    # confirmation. Un flash resterait en attente et surgirait plus tard
    # dans les reglages, hors de propos.
    if request.session.get("user_id") == user.id:
        return RedirectResponse("/", status_code=303)

    return templates.TemplateResponse(
        request, "login.html",
        {
            "mode": "login",
            "allow_registration": settings.allow_registration,
            "info": t('Adresse confirmee. Tu peux te connecter.'),
        },
    )


# ------------------------------------------------ demandes d'acces
#
# REGISTRATION_MODE=candidature : voir candidatures.py pour le parcours.


def send_access_mail(email: str, subject: str, body: str) -> None:
    """Mails du parcours de demande d'acces (confirmation, invitation, refus)."""
    succes, detail = send_email(email, subject, body)
    if not succes:
        log.warning("Mail de demande d'acces non envoye : %s", detail)


def _page_candidature(request: Request, etat: str, **extra):
    contexte = {
        "etat": etat,
        "activites": candidatures.ACTIVITES,
        "outils": candidatures.OUTILS,
        "sources": candidatures.SOURCES,
        "usage_min": candidatures.USAGE_MIN,
        "usage_max": candidatures.USAGE_MAX,
        "valeurs": {},
        "erreurs": [],
    }
    contexte.update(extra)
    statut = contexte.pop("status_code", 200)
    return templates.TemplateResponse(request, "candidature.html", contexte, status_code=statut)


def _hors_candidature(request: Request):
    """None si les demandes sont ouvertes, sinon la redirection a faire."""
    if request.session.get("user_id"):
        return RedirectResponse("/", status_code=303)
    mode = candidatures.mode()
    if mode == "candidature":
        return None
    if mode == "open":
        return RedirectResponse("/register", status_code=303)
    return redirect_to_login()


@app.get("/candidature")
def candidature_form(request: Request):
    if (detour := _hors_candidature(request)) is not None:
        return detour
    g = google_candidature(request)
    if g:
        # 3.6 : arrive de « Continuer avec Google » sans compte ni demande.
        return _page_candidature(request, "formulaire", google=g,
                                 valeurs={"email": g["email"], "name": g["name"]})
    return _page_candidature(request, "formulaire")


@app.post("/candidature")
async def candidature_submit(
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if (detour := _hors_candidature(request)) is not None:
        return detour
    form = await request.form()

    ip = ratelimit.ip_key(request)
    attente = ratelimit.bloque("candidature_ip", ip)
    if attente:
        return _page_candidature(request, "formulaire", valeurs=dict(form),
                                 erreurs=[ratelimit.message(attente)], status_code=429)
    ratelimit.compter("candidature_ip", ip)

    # Champ piege, invisible pour une personne : un robot qui remplit tout
    # recoit la meme page de succes, sans que rien ne soit enregistre.
    if str(form.get("website", "")).strip():
        log.info("Demande d'acces ignoree (champ piege rempli)")
        return _page_candidature(request, "envoyee", email="")

    valeurs, erreurs = candidatures.nettoyer(dict(form))
    # 3.6 : adresse prouvee par Google dans cette session ? Elle compte
    # seulement si c'est bien celle envoyee (le champ en lecture seule peut
    # etre modifie dans le navigateur : on compare a la session).
    g = google_candidature(request)
    par_google = bool(g) and valeurs.get("email") == g["email"]
    if erreurs:
        return _page_candidature(request, "formulaire", valeurs=valeurs, erreurs=erreurs,
                                 google=g if par_google else None, status_code=400)

    attente = ratelimit.bloque("candidature_email", valeurs["email"])
    if attente:
        return _page_candidature(request, "formulaire", valeurs=valeurs,
                                 erreurs=[ratelimit.message(attente)], status_code=429)
    ratelimit.compter("candidature_email", valeurs["email"])

    try:
        demande = candidatures.soumettre(db, valeurs, i18n.langue())
    except candidatures.TropDeDemandes:
        log.warning("Demande d'acces refusee : trop de demandes en attente")
        return _page_candidature(
            request, "formulaire", valeurs=valeurs, status_code=503,
            erreurs=[t("Les demandes d'acces sont trop nombreuses pour le moment. Reessaie dans quelques jours.")])
    if demande is not None and par_google:
        # Google a deja prouve l'adresse : pas de lien de confirmation, la
        # demande part tout de suite chez l'administrateur.
        request.session.pop(GOOGLE_CANDIDATURE, None)
        demande.status = DEMANDE_EN_ATTENTE
        demande.confirmed_at = datetime.now()
        db.commit()
        sujet, corps = candidatures.mail_admin(demande)
        background.add_task(notify_admin, sujet, corps)
        log.info("Demande d'acces n° %s enregistree, adresse prouvee par Google", demande.id)
        return _page_candidature(request, "confirmee", google=True)
    if demande is not None:
        sujet, corps = candidatures.mail_confirmation(demande)
        background.add_task(send_access_mail, demande.email, sujet, corps)
        log.info("Demande d'acces enregistree (n° %s), lien de confirmation envoye", demande.id)
    return _page_candidature(request, "envoyee", email=valeurs["email"],
                             heures=settings.candidature_confirm_hours)


def notify_admin(subject: str, body: str) -> None:
    destinataire = settings.admin_email.strip()
    if not destinataire:
        return
    succes, detail = send_email(destinataire, subject, body)
    if not succes:
        log.warning("Avis a l'administrateur non envoye : %s", detail)


@app.get("/candidature/confirmer/{token}")
def candidature_confirm(
    token: str,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    etat, demande, premiere_fois = candidatures.confirmer(db, token)
    if etat != "ok":
        message = (t("Ce lien a expire : la demande a ete effacee. Tu peux en refaire une.")
                   if etat == "expire" else t("Ce lien n'est pas valide, ou la demande a ete effacee."))
        return _page_candidature(request, "erreur", message=message, status_code=400)
    if premiere_fois:
        sujet, corps = candidatures.mail_admin(demande)
        background.add_task(notify_admin, sujet, corps)
        log.info("Demande d'acces n° %s confirmee", demande.id)
    return _page_candidature(request, "confirmee")


@app.get("/invitation/{token}")
def invitation_form(token: str, request: Request, db: Session = Depends(get_db)):
    etat, demande = candidatures.lire_invitation(db, token)
    if etat != "ok":
        return _invitation_erreur(request, etat)
    if db.execute(select(User.id).where(User.email == demande.email)).first():
        db.delete(demande)
        db.commit()
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "login", "info": t("Cette adresse a deja un compte : connecte-toi.")})
    return templates.TemplateResponse(
        request, "invitation.html", {"demande": demande, "token": token})


def _invitation_erreur(request: Request, etat: str):
    message = (t("Cette invitation a expire. Demande a la personne qui gere le service de te la renvoyer.")
               if etat == "expire"
               else t("Cette invitation n'est plus valable : elle a deja servi, ou une plus recente l'a remplacee."))
    return templates.TemplateResponse(
        request, "login.html", {"mode": "login", "error": message}, status_code=400)


@app.post("/invitation/{token}")
def invitation_submit(
    token: str,
    request: Request,
    background: BackgroundTasks,
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    etat, demande = candidatures.lire_invitation(db, token)
    if etat != "ok":
        return _invitation_erreur(request, etat)
    if len(password) < 8:
        return templates.TemplateResponse(
            request, "invitation.html",
            {"demande": demande, "token": token,
             "error": t('Le mot de passe doit faire au moins 8 caracteres.')},
            status_code=400)

    email, lang, retour_ok = demande.email, demande.lang, demande.feedback_ok
    # La demande est effacee des que le compte existe : elle n'a plus de
    # raison d'etre, et l'invitation ne doit pas servir deux fois.
    db.delete(demande)
    db.commit()
    user = _nouveau_compte(db, email, password, lang, feedback_ok=retour_ok)
    if user is None:
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "login", "info": t("Cette adresse a deja un compte : connecte-toi.")})
    log.info("Compte cree sur invitation")
    # L'adresse est prouvee : l'invitation a ete ouverte depuis cette boite.
    return _ouvrir_compte(request, background, db, user, verifiee=True)


# ------------------------------------------------ connexion avec Google (3.6)
#
# Voir app/oidc_google.py pour l'echange avec Google. Ici : que faire de
# l'identite recue. L'identite Google est reconnue par son « sub », jamais
# par l'adresse seule. L'adresse ne sert qu'a retrouver un compte ou une
# demande d'acces existants, et SEULEMENT si Google la dit verifiee.

MAIL_GOOGLE_RELIE = """Bonjour,

Un compte Google ({google}) vient d'etre relie a ton compte Taskflow.
Tu peux maintenant te connecter avec le bouton « Continuer avec Google ».

Si ce n'est pas toi, connecte-toi avec ton mot de passe, delie Google
dans Reglages > Connexion avec Google, puis change ton mot de passe ; ou utilise
« Mot de passe oublie » sur la page de connexion ({lien})."""

GOOGLE_CANDIDATURE = "google_candidature"


def _page_login(request: Request, *, error: str = "", info: str = "", status: int = 200):
    return templates.TemplateResponse(
        request, "login.html",
        {"mode": "login", "allow_registration": settings.allow_registration,
         "error": error, "info": info},
        status_code=status,
    )


def _relier_google(db: Session, user: User, ident: dict) -> UserIdentity:
    lien = UserIdentity(user_id=user.id, provider="google", subject=ident["sub"],
                        email=ident["email"], last_used_at=datetime.now())
    db.add(lien)
    db.commit()
    return lien


def _mail_google_relie(background: BackgroundTasks, user: User, email_google: str) -> None:
    with i18n.en_langue(user.lang):
        sujet = t("Taskflow : Google a ete relie a ton compte")
        corps = tm(MAIL_GOOGLE_RELIE, google=email_google, lien=lien_forgot())
    background.add_task(_send_quiet, user.email, sujet, corps)


def _compte_google_neuf(db: Session, ident: dict, lang: str,
                        feedback_ok: bool = False) -> User | None:
    """Compte cree par Google : mot de passe aleatoire que personne ne
    connait (has_password faux), adresse prouvee par Google."""
    user = _nouveau_compte(db, ident["email"], secrets.token_urlsafe(32), lang,
                           feedback_ok=feedback_ok)
    if user is None:
        return None
    user.has_password = False
    db.commit()
    _relier_google(db, user, ident)
    return user


@app.get("/auth/google")
def google_debut(request: Request, intent: str = "login"):
    if not settings.google_actif:
        raise HTTPException(status_code=404)
    if intent == "link" and not request.session.get("user_id"):
        return redirect_to_login()
    if intent != "link" and request.session.get("user_id"):
        return RedirectResponse("/", status_code=303)
    attente = ratelimit.bloque("google_ip", ratelimit.ip_key(request))
    if attente:
        return _page_login(request, error=ratelimit.message(attente), status=429)
    ratelimit.compter("google_ip", ratelimit.ip_key(request))
    return RedirectResponse(oidc_google.debut(request.session, intent), status_code=303)


@app.get("/auth/google/retour")
def google_retour(
    request: Request,
    background: BackgroundTasks,
    code: str = "",
    state: str = "",
    error: str = "",
    db: Session = Depends(get_db),
):
    if not settings.google_actif:
        raise HTTPException(status_code=404)
    ctx = oidc_google.reprendre(request.session, state)
    if ctx is None:
        return _page_login(request, status=400, error=t(
            "La connexion avec Google a expire ou n'a pas ete demandee depuis ce navigateur. Recommence."))
    intention = ctx.get("intent", "login")
    if error:
        # Le plus souvent : « Annuler » sur l'ecran de Google.
        if intention == "link" and request.session.get("user_id"):
            flash(request, t("Liaison avec Google annulee."), "error")
            return RedirectResponse("/settings#compte", status_code=303)
        return _page_login(request, info=t("Connexion avec Google annulee."))
    try:
        ident = oidc_google.identite(code, ctx)
    except oidc_google.ErreurGoogle:
        message = t("Google n'a pas pu confirmer ton identite. Reessaie dans un instant.")
        if intention == "link" and request.session.get("user_id"):
            flash(request, message, "error")
            return RedirectResponse("/settings#compte", status_code=303)
        return _page_login(request, error=message, status=502)

    lien = db.execute(select(UserIdentity).where(
        UserIdentity.provider == "google", UserIdentity.subject == ident["sub"])).scalar_one_or_none()

    # --- Relier depuis Reglages (deja connecte avec son mot de passe)
    if intention == "link":
        try:
            moi = current_user(request, db)
        except (NotAuthenticated, EmailNotVerified):
            return redirect_to_login()
        if lien is not None:
            flash(request, t("Ce compte Google est deja relie a Taskflow.") if lien.user_id == moi.id
                  else t("Ce compte Google est deja relie a un autre compte Taskflow."),
                  "ok" if lien.user_id == moi.id else "error")
            return RedirectResponse("/settings#compte", status_code=303)
        if any(i.provider == "google" for i in moi.identities):
            flash(request, t("Un autre compte Google est deja relie : delie-le d'abord."), "error")
            return RedirectResponse("/settings#compte", status_code=303)
        _relier_google(db, moi, ident)
        _mail_google_relie(background, moi, ident["email"])
        log.info("Google relie au compte %s depuis les reglages", moi.id)
        flash(request, t("Ton compte Google {0} est maintenant relie a Taskflow.", ident["email"]))
        return RedirectResponse("/settings#compte", status_code=303)

    # --- Se connecter : identite deja reliee
    if lien is not None:
        user = lien.user
        if user.email_verified_at is None:
            user.email_verified_at = datetime.now()
        lien.last_used_at = datetime.now()
        lien.email = ident["email"] or lien.email
        db.commit()
        return _entrer(request, db, user)

    # Sans adresse verifiee par Google, on ne rapproche rien.
    if not ident["email"] or not ident["email_verified"]:
        return _page_login(request, status=400, error=t(
            "Google n'a pas confirme l'adresse de ce compte : connecte-toi avec ton adresse et ton mot de passe."))
    email = ident["email"]

    # --- Un compte Taskflow a deja cette adresse : fusion
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is not None:
        if user.email_verified_at is None:
            # Compte jamais confirme : n'importe qui a pu le creer avec cette
            # adresse et un mot de passe a lui. Le relier donnerait a ce
            # quelqu'un l'acces a ce que la vraie personne y mettra.
            return _page_login(request, status=409, error=t(
                "Un compte Taskflow non confirme existe avec cette adresse. Utilise « Mot de passe oublie » pour en prendre le controle, puis relie Google depuis Reglages."))
        if any(i.provider == "google" for i in user.identities):
            return _page_login(request, status=409, error=t(
                "Ce compte Taskflow est deja relie a un autre compte Google. Connecte-toi avec celui-la, ou avec ton mot de passe."))
        if user.suspended_at is None:
            _relier_google(db, user, ident)
            _mail_google_relie(background, user, email)
            log.info("Google relie automatiquement au compte %s (meme adresse verifiee)", user.id)
            flash(request, t("Ton compte Google {0} est maintenant relie a Taskflow. Un mail de confirmation t'a ete envoye.", email))
        return _entrer(request, db, user)

    # --- Pas de compte : selon le mode d'inscription
    mode = candidatures.mode()
    if mode == "closed":
        return _page_login(request, status=403, error=t(
            "Aucun compte Taskflow n'est associe a ce compte Google, et les inscriptions sont fermees."))
    if mode == "open":
        user = _compte_google_neuf(db, ident, i18n.langue())
        if user is None:
            return _page_login(request, error=t("Cette adresse est deja utilisee."), status=409)
        log.info("Compte cree avec Google (inscription libre)")
        return _ouvrir_compte(request, background, db, user, verifiee=True)

    # mode candidature : ou en est la demande de cette adresse ?
    demande = db.execute(
        select(AccessRequest).where(AccessRequest.email == email).order_by(AccessRequest.id.desc())
    ).scalars().first()
    if demande is not None and demande.status == DEMANDE_NON_CONFIRMEE:
        # Formulaire rempli mais lien jamais ouvert : Google prouve l'adresse,
        # c'est la meme preuve que le lien. La demande part chez l'administrateur.
        demande.status = DEMANDE_EN_ATTENTE
        demande.confirmed_at = datetime.now()
        db.commit()
        sujet, corps = candidatures.mail_admin(demande)
        background.add_task(notify_admin, sujet, corps)
        log.info("Demande d'acces n° %s confirmee par Google", demande.id)
    if demande is not None and demande.status == DEMANDE_EN_ATTENTE:
        return _page_login(request, info=t(
            "Ta demande d'acces du {0} est bien enregistree et attend d'etre validee. Tu recevras un mail des qu'elle sera acceptee ; ensuite, ce bouton Google t'ouvrira directement ton compte.",
            fmt_date(demande.confirmed_at or demande.created_at)))
    if demande is not None and demande.status == DEMANDE_ACCEPTEE:
        if candidatures.invitation_expiree(demande):
            return _page_login(request, status=410, error=t(
                "Ta demande a ete acceptee, mais l'invitation a expire. Demande a la personne qui gere le service de te la renvoyer."))
        retour_ok, lang = demande.feedback_ok, demande.lang
        user = _compte_google_neuf(db, ident, lang, feedback_ok=retour_ok)
        if user is None:
            return _page_login(request, info=t("Cette adresse a deja un compte : connecte-toi."))
        db.delete(demande)
        db.commit()
        log.info("Compte cree avec Google sur demande acceptee")
        return _ouvrir_compte(request, background, db, user, verifiee=True)
    if demande is not None and demande.status == DEMANDE_REFUSEE:
        return _page_login(request, info=t(
            "Ta demande d'acces precedente n'a pas ete retenue. Tu peux en refaire une plus tard depuis « Demander un acces »."))

    # Aucune demande : formulaire de demande, adresse deja prouvee.
    request.session[GOOGLE_CANDIDATURE] = {
        "email": email, "name": ident["name"], "t": int(datetime.now().timestamp())}
    return RedirectResponse("/candidature", status_code=303)


def google_candidature(request: Request) -> dict | None:
    """Adresse prouvee par Google pour le formulaire de demande, si elle a
    moins de 30 minutes."""
    g = request.session.get(GOOGLE_CANDIDATURE)
    if not isinstance(g, dict) or datetime.now().timestamp() - g.get("t", 0) > 1800:
        return None
    return g


@app.post("/settings/google/delier")
def google_delier(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not user.has_password:
        flash(request, t("Choisis d'abord un mot de passe : sans lui, tu ne pourrais plus entrer dans ton compte."), "error")
        return RedirectResponse("/settings#compte", status_code=303)
    for lien in list(user.identities):
        if lien.provider == "google":
            db.delete(lien)
    db.commit()
    log.info("Google delie du compte %s", user.id)
    flash(request, t("Google est delie. Tu te connectes maintenant avec ton adresse et ton mot de passe."))
    return RedirectResponse("/settings#compte", status_code=303)


@app.post("/settings/mot-de-passe/lien")
def mot_de_passe_lien(
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
):
    """Compte cree avec Google : il n'a pas de mot de passe a lui. On lui
    envoie le lien de reinitialisation, comme « Mot de passe oublie »."""
    with i18n.en_langue(user.lang):
        sujet, corps = verification.build_reset_message(user.id, user.email, user.password_hash)
    background.add_task(_send_quiet, user.email, sujet, corps)
    flash(request, t("Un lien pour choisir ton mot de passe vient de partir vers {0}.", user.email))
    return RedirectResponse("/settings#compte", status_code=303)


# ------------------------------------------------ mails de securite
#
# Textes complets, cle de traduction comprise (voir i18n.tm) : un mail est du
# texte brut, sa mise en ligne fait partie du message.

MAIL_MDP_REINITIALISE = """Bonjour,

Le mot de passe de ton compte Taskflow vient d'etre change avec un lien
de reinitialisation. Tous tes appareils ont ete deconnectes.

Si ce n'est pas toi, demande tout de suite un nouveau lien depuis la
page de connexion ({lien}) et previens l'administrateur du service."""

MAIL_MDP_CHANGE = """Bonjour,

Le mot de passe de ton compte Taskflow vient d'etre change depuis les
reglages. Tes autres appareils ont ete deconnectes.

Si ce n'est pas toi, utilise « Mot de passe oublie » sur la page de
connexion ({lien})."""

MAIL_ADRESSE_CHANGEE = """Bonjour,

L'adresse de connexion de ton compte Taskflow vient d'etre remplacee
par {nouvelle}. Les rappels partiront desormais vers cette nouvelle
adresse.

Si ce n'est pas toi, previens l'administrateur du service au plus vite."""


def lien_forgot() -> str:
    return f"{settings.base_url.rstrip('/')}/forgot"


# ------------------------------------------------ mot de passe oublie


def _send_quiet(email: str, subject: str, body: str) -> None:
    """Envoi en tache de fond, echec seulement journalise.

    Pour « mot de passe oublie », la reponse affichee doit etre la meme que
    le compte existe ou non. Envoyer apres la reponse garantit aussi le meme
    temps de reponse : sinon, une page plus lente trahirait l'envoi d'un mail,
    donc l'existence du compte.
    """
    succes, detail = send_email(email, subject, body)
    if not succes:
        log.warning("Mail non envoye a %s : %s", email, detail)


@app.get("/forgot")
def forgot_form(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "forgot.html", {"sent": False})


@app.post("/forgot")
def forgot_submit(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(""),
    db: Session = Depends(get_db),
):
    email = email.strip().lower()
    ip = ratelimit.ip_key(request)
    attente = max(ratelimit.bloque("forgot_ip", ip), ratelimit.bloque("forgot_email", email))
    if attente:
        return templates.TemplateResponse(
            request, "forgot.html",
            {"sent": False, "error": ratelimit.message(attente), "email": email},
            status_code=429,
        )
    ratelimit.compter("forgot_ip", ip)
    ratelimit.compter("forgot_email", email)

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none() if email else None
    if user is not None:
        # Dans la langue du compte, pas celle de la page.
        with i18n.en_langue(user.lang):
            sujet, corps = verification.build_reset_message(user.id, user.email, user.password_hash)
        background.add_task(_send_quiet, user.email, sujet, corps)
        log.info("Lien de reinitialisation demande pour le compte %s", user.id)

    # Meme page que le compte existe ou non : ce formulaire ne doit pas
    # servir a verifier qui est inscrit.
    return templates.TemplateResponse(request, "forgot.html", {"sent": True, "email": email})


def _reset_user(db: Session, token: str) -> tuple[User | None, str]:
    """Compte vise par un lien de reinitialisation, ou (None, raison)."""
    etat, data = verification.read_reset_token(token)
    if etat != "ok":
        return None, etat
    user = db.get(User, data["uid"])
    if user is None or not verification.reset_token_matches(data, user.password_hash):
        # Mot de passe deja change depuis l'envoi : le lien a servi, ou un
        # lien plus recent a ete utilise. Dans les deux cas, il est mort.
        return None, "utilise"
    return user, "ok"


RESET_ERREURS = {
    "expire": 'Ce lien a expire (il est valable 1 heure). Demandes-en un nouveau.',
    "utilise": 'Ce lien a deja servi. Si tu as encore besoin de changer ton mot de passe, demande un nouveau lien.',
    "invalide": "Ce lien n'est pas valide. Verifie qu'il a ete copie en entier, ou demande-en un nouveau.",
}


@app.get("/reset/{token}")
def reset_form(token: str, request: Request, db: Session = Depends(get_db)):
    user, etat = _reset_user(db, token)
    if user is None:
        return templates.TemplateResponse(
            request, "forgot.html", {"sent": False, "error": t(RESET_ERREURS[etat])}, status_code=400
        )
    return templates.TemplateResponse(
        request, "reset.html", {"token": token, "email": verification.masquer(user.email)}
    )


@app.post("/reset/{token}")
def reset_submit(
    token: str,
    request: Request,
    background: BackgroundTasks,
    password: str = Form(""),
    confirm: str = Form(""),
    db: Session = Depends(get_db),
):
    user, etat = _reset_user(db, token)
    if user is None:
        return templates.TemplateResponse(
            request, "forgot.html", {"sent": False, "error": t(RESET_ERREURS[etat])}, status_code=400
        )
    erreur = None
    if len(password) < 8:
        erreur = t("Le mot de passe doit faire au moins 8 caracteres.")
    elif password != confirm:
        erreur = t("Les deux saisies sont differentes.")
    if erreur:
        return templates.TemplateResponse(
            request, "reset.html",
            {"token": token, "email": verification.masquer(user.email), "error": erreur},
            status_code=400,
        )

    user.password_hash = hash_password(password)
    user.has_password = True   # 3.6 : compte cree avec Google, mot de passe choisi
    # Le lien est arrive dans cette boite : l'adresse est de fait confirmee.
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now()
    # Quiconque utilisait l'ancien mot de passe est mis dehors, partout.
    end_all_sessions(None, user)
    db.commit()
    ratelimit.effacer("login_email", user.email)
    log.info("Mot de passe reinitialise par lien pour le compte %s", user.id)

    with i18n.en_langue(user.lang):
        sujet, corps = t("Taskflow : ton mot de passe a ete change"), tm(MAIL_MDP_REINITIALISE, lien=lien_forgot())
    background.add_task(_send_quiet, user.email, sujet, corps)

    logout_user(request)
    return templates.TemplateResponse(
        request, "login.html",
        {"mode": "login", "allow_registration": settings.allow_registration,
         "info": t('Mot de passe change. Tu peux te connecter.')},
    )


@app.post("/lang")
def change_language(
    request: Request,
    lang: str = Form("fr"),
    next: str = Form("/"),
    db: Session = Depends(get_db),
):
    """Interrupteur FR / EN, present sur toutes les pages, connexion comprise.

    Accessible sans compte. Si une session est ouverte, le choix est aussi
    enregistre sur le compte : c'est lui qui decide de la langue des mails.
    """
    lang = i18n.valide(lang)
    uid = request.session.get("user_id")
    if uid:
        user = db.get(User, uid)
        # Meme controle que current_user_any : un cookie revoque ne modifie
        # plus rien sur le compte (il garde juste le choix dans le cookie).
        if user is not None and session_valide(request, user):
            user.lang = lang
            db.commit()
    reponse = RedirectResponse(safe_redirect(next, "/"), status_code=303)
    set_lang_cookie(reponse, lang)
    return reponse


@app.post("/logout")
def logout(request: Request):
    logout_user(request)
    return RedirectResponse("/login", status_code=303)


# ---------------------------------------------------------------- dashboard


@app.get("/")
def dashboard(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    # Premier passage : la presentation d'abord. Le tableau de bord d'un
    # compte neuf n'a rien a montrer, autant employer ce moment a expliquer.
    if user.onboarded_at is None:
        return RedirectResponse("/welcome", status_code=303)

    now = datetime.now()
    today_end = datetime.combine(now.date(), datetime.max.time())
    week_end = now + timedelta(days=7)

    open_tasks = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(Task.user_id == user.id, Task.status != STATUS_DONE)
            .order_by(Task.deadline.is_(None), Task.deadline)
        )
        .scalars()
        .all()
    )

    overdue = [t for t in open_tasks if t.deadline and t.deadline < now]
    today = [t for t in open_tasks if t.deadline and now <= t.deadline <= today_end]
    week = [t for t in open_tasks if t.deadline and today_end < t.deadline <= week_end]
    someday = [t for t in open_tasks if t.deadline is None]

    done_week = db.execute(
        select(func.count(Task.id)).where(
            Task.user_id == user.id,
            Task.status == STATUS_DONE,
            Task.completed_at >= now - timedelta(days=7),
        )
    ).scalar_one()

    # temps restant estime par categorie
    by_category: dict[str, dict] = {}
    for task in open_tasks:
        key = task.category.name if task.category else t("Sans categorie")
        color = task.category.color if task.category else "#8A8F98"
        entry = by_category.setdefault(key, {"minutes": 0, "count": 0, "color": color})
        entry["minutes"] += task.estimated_minutes or 0
        entry["count"] += 1
    categories_summary = sorted(
        by_category.items(), key=lambda kv: kv[1]["minutes"], reverse=True
    )
    max_cat_minutes = max([v["minutes"] for _, v in categories_summary] or [1]) or 1

    return templates.TemplateResponse(
        request, "dashboard.html",
        {
            "user": user,
            "page": "dashboard",
            "live": True,
            "flash": pop_flash(request),
            "overdue": overdue,
            "today": today,
            "week": week,
            "someday": someday,
            "done_week": done_week,
            "total_open_minutes": sum(t.estimated_minutes or 0 for t in open_tasks),
            "load": day_load(db, user, now.date(), 7),
            # 3.0 : invitations a un projet partage, en attente de reponse.
            "invitations_projets": projets.invitations_pour(db, user),
            "categories_summary": categories_summary,
            "max_cat_minutes": max_cat_minutes,
            "bias": estimation_bias(db, user.id),
            # 2.7 : ecart estime / reel mois par mois, et rappel discret tant
            # que la capacite par defaut n'a jamais ete revue.
            "precision": suivi.precision_par_mois(db, user.id),
            "capacite_a_revoir": user.capacity_set_at is None,
            # Activites du jour, affichees a cote des taches et non parmi
            # elles : ce n'est pas du travail, c'est du temps en moins.
            "activities_today": slots_between(
                user_activities(db, user), now.date(), now.date()
            ).get(now.date(), []),
        },
    )


# ---------------------------------------------------------------- taches


@app.get("/tasks")
def task_list(
    request: Request,
    status: str = Query("open"),
    category: int | None = Query(None),
    day: str | None = Query(None),
    page: int = Query(1),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Task)
        .options(joinedload(Task.category))
        .where(Task.user_id == user.id)
    )
    if status == "open":
        stmt = stmt.where(Task.status != STATUS_DONE)
    elif status in (STATUS_TODO, STATUS_DOING, STATUS_DONE):
        stmt = stmt.where(Task.status == status)
    if category:
        stmt = stmt.where(Task.category_id == category)

    # filtre journee : arrive depuis la barre de charge du tableau de bord
    active_day = None
    if day:
        try:
            active_day = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            active_day = None
    if active_day:
        stmt = stmt.where(
            Task.deadline >= datetime.combine(active_day, datetime.min.time()),
            Task.deadline <= datetime.combine(active_day, datetime.max.time()),
        )

    if status == STATUS_DONE:
        stmt = stmt.order_by(Task.completed_at.desc())
    else:
        stmt = stmt.order_by(Task.deadline.is_(None), Task.deadline, Task.priority)

    # Deux requetes plutot qu'une : le total et le cumul portent sur tout le
    # filtre, pas sur la page affichee. Compter les lignes rendues donnerait
    # « 50 taches » quoi qu'il arrive.
    sub = stmt.order_by(None).subquery()
    counts = db.execute(
        select(func.count(), func.coalesce(func.sum(sub.c.estimated_minutes), 0))
        .select_from(sub)
    ).one()
    nav = paginate(page, counts[0])

    tasks = list(db.execute(stmt.limit(nav["size"]).offset(nav["offset"])).scalars())
    return templates.TemplateResponse(
        request, "tasks.html",
        {
            "user": user,
            "page": "tasks",
            "live": True,
            "flash": pop_flash(request),
            "tasks": tasks,
            "categories": user_categories(db, user),
            "status": status,
            "active_category": category,
            "active_day": active_day,
            "nav": nav,
            "total_minutes": counts[1],
        },
    )


@app.get("/tasks/new")
def task_new(
    request: Request,
    day: str | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prefill = None
    if day:
        try:
            prefill = f"{datetime.strptime(day, '%Y-%m-%d'):%Y-%m-%d}T18:00"
        except ValueError:
            prefill = None
    return templates.TemplateResponse(
        request, "task_form.html",
        {
            "user": user,
            "page": "tasks",
            "task": None,
            "categories": user_categories(db, user),
            "prefill_deadline": prefill,
            "category_fields": category_fields_payload(db, user),
            "task_attrs": {},
        },
    )


@app.post("/tasks/new")
async def task_create(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # lecture brute du formulaire : les champs attr_<id> dependent de la
    # categorie choisie, leurs noms ne sont pas connus a l'avance
    form = await request.form()

    category = get_or_create_category(
        db, user, form.get("category_id"), form.get("new_category")
    )
    task = Task(
        user_id=user.id,
        category_id=category.id if category else None,
        title=une_ligne(form.get("title"), 300),
        notes=(form.get("notes") or "").strip(),
        deadline=parse_deadline(form.get("deadline")),
        estimated_minutes=duration_from_form(form, "estimated_minutes"),
        priority=parse_int(form.get("priority")) or 2,
    )
    apply_attributes(db, task, category, form)
    apply_reminder_settings(task, form)
    apply_repeat_settings(task, form)
    db.add(task)
    db.commit()
    return RedirectResponse("/tasks", status_code=303)


def _quick_category(db: Session, user: User, nom: str | None) -> Category | None:
    """#Nom : la categorie existante de ce nom (sans tenir compte de la
    casse), ou une nouvelle. Meme logique que le champ « nouvelle categorie »
    du formulaire complet."""
    return get_or_create_category(db, user, None, nom) if nom else None


@app.get("/api/quickadd")
def api_quickadd(
    text: str = Query(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Apercu de l'ajout rapide : ce qui sera cree, sans rien creer."""
    r = quickadd.parse(text)
    minutes, apprise = r["minutes"], False
    if minutes is None and r["title"]:
        cat = None
        if r["category"]:
            cat = db.execute(select(Category).where(
                Category.user_id == user.id,
                func.lower(Category.name) == r["category"].lower(),
            )).scalar_one_or_none()
        suggestion = suggest_minutes(db, user.id, cat.id if cat else None)
        if suggestion.get("minutes"):
            minutes, apprise = suggestion["minutes"], True
    return JSONResponse({
        "title": r["title"],
        "recognized": r["recognized"],
        "learned_minutes": quickadd.minutes_lisibles(minutes) if apprise else None,
    }, headers={"Cache-Control": "no-store"})


@app.post("/tasks/quick")
def task_quick_create(
    request: Request,
    text: str = Form(""),
    next: str = Form("/"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    retour = safe_redirect(next, "/")
    r = quickadd.parse(text)
    if not r["title"]:
        flash(request, t("Il manque le titre de la tache : ecris ce qu'il y a a faire, puis la date ou la duree si tu veux."), "error")
        return RedirectResponse(retour, status_code=303)

    categorie = _quick_category(db, user, r["category"])
    minutes, apprise = r["minutes"], False
    if minutes is None:
        # Pas de duree tapee : celle que Taskflow a apprise pour ce genre de
        # tache, comme le formulaire complet le propose.
        suggestion = suggest_minutes(db, user.id, categorie.id if categorie else None)
        if suggestion.get("minutes"):
            minutes, apprise = suggestion["minutes"], True

    task = Task(
        user_id=user.id,
        category_id=categorie.id if categorie else None,
        title=une_ligne(r["title"], 300),
        notes="",
        deadline=r["deadline"],
        estimated_minutes=minutes,
        priority=r["priority"] or 2,
    )
    db.add(task)
    db.commit()

    details = list(r["recognized"])
    if apprise:
        details.append(t("duree apprise {0}", quickadd.minutes_lisibles(minutes)))
    if details:
        message = t("Tache ajoutee : {0} ({1}).", task.title, ", ".join(details))
    else:
        message = t("Tache ajoutee : {0}.", task.title)
    flash(request, message, link=f"/tasks/{task.id}/edit")
    return RedirectResponse(retour, status_code=303)


# ------------------------------------------------------------ import


@app.get("/import")
def import_page(request: Request, user: User = Depends(current_user)):
    return templates.TemplateResponse(
        request, "import.html",
        {"user": user, "page": "tasks", "flash": pop_flash(request)},
    )


@app.get("/import/modele.csv")
def import_template(user: User = Depends(current_user)):
    """Modele a remplir dans Excel ou LibreOffice. Point-virgule et BOM
    UTF-8 : c'est ce qu'Excel en francais ouvre directement en colonnes."""
    return Response(
        ("\ufeff" + (importer.MODELE_CSV_EN if i18n.langue() == "en" else importer.MODELE_CSV)).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="taskflow-modele-import.csv"'},
    )


@app.post("/import")
async def import_analyse(
    request: Request,
    upload: UploadFile = File(...),
    user: User = Depends(current_user),
):
    attente = ratelimit.bloque("import", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/import", status_code=303)
    ratelimit.compter("import", str(user.id))
    # Lecture bornee : un fichier enorme n'est jamais charge en entier.
    contenu = await upload.read(importer.MAX_OCTETS + 1)
    try:
        # L'analyse tourne dans un thread : pendant ce temps, le serveur
        # continue de repondre aux autres comptes.
        resultat = await run_in_threadpool(importer.analyser, upload.filename or "", contenu)
    except ValueError as e:
        flash(request, str(e), "error")
        return RedirectResponse("/import", status_code=303)

    # Un seul import en attente par compte : un nouvel apercu remplace le
    # precedent au lieu de s'empiler sur le disque.
    importer.oublier(user.id)
    jeton = importer.mettre_en_attente(user.id, resultat)
    taches = resultat["tasks"]
    return templates.TemplateResponse(
        request, "import_preview.html",
        {
            "user": user,
            "page": "tasks",
            "token": jeton,
            "format": resultat["format"],
            "tasks": taches[:50],
            "total": len(taches),
            "done_count": sum(1 for t in taches if t["done"]),
            "categories": sorted({t["category"] for t in taches if t["category"]}),
            "warnings": resultat["warnings"][:20],
            "warnings_total": len(resultat["warnings"]),
        },
    )


@app.post("/import/confirm")
def import_confirm(
    request: Request,
    token: str = Form(""),
    include_done: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    data = importer.reprendre(user.id, token)
    if data is None:
        flash(request, t('Cet import a expire (1 heure) ou a deja ete fait. Redepose le fichier.'), "error")
        return RedirectResponse("/import", status_code=303)

    garder_faites = include_done == "1"
    categories: dict[str, Category | None] = {}
    crees = faites = 0
    maintenant = datetime.now()
    for tache in data["tasks"]:
        if tache["done"] and not garder_faites:
            continue
        nom = tache["category"]
        if nom and nom.lower() not in categories:
            categories[nom.lower()] = get_or_create_category(db, user, None, nom)
        cat = categories.get(nom.lower()) if nom else None
        db.add(Task(
            user_id=user.id,
            category_id=cat.id if cat else None,
            title=une_ligne(tache["title"], 300),
            notes=tache["notes"],
            deadline=tache["deadline"],
            estimated_minutes=tache["minutes"],
            priority=tache["priority"],
            status=STATUS_DONE if tache["done"] else STATUS_TODO,
            completed_at=maintenant if tache["done"] else None,
        ))
        crees += 1
        faites += 1 if tache["done"] else 0
    db.commit()
    importer.oublier(user.id, token)
    log.info("Import %s : %s tache(s) pour le compte %s", data["format"], crees, user.id)

    if faites:
        message = t("{0} tache(s) importee(s) depuis {1}, dont {2} deja terminee(s).",
                    crees, data["format"], faites)
    else:
        message = t("{0} tache(s) importee(s) depuis {1}.", crees, data["format"])
    flash(request, message)
    return RedirectResponse("/tasks", status_code=303)


@app.post("/import/cancel")
def import_cancel(
    request: Request,
    token: str = Form(""),
    user: User = Depends(current_user),
):
    importer.oublier(user.id, token)
    flash(request, t("Import abandonne : rien n'a ete cree."))
    return RedirectResponse("/import", status_code=303)


@app.get("/tasks/{task_id}/edit")
def task_edit(
    task_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if task is None:
        return RedirectResponse("/tasks", status_code=303)
    return templates.TemplateResponse(
        request, "task_form.html",
        {
            "user": user,
            "page": "tasks",
            "task": task,
            "categories": user_categories(db, user),
            "prefill_deadline": None,
            "category_fields": category_fields_payload(db, user),
            "task_attrs": task_attribute_values(task),
            # Les refus de piece jointe (format, taille, quota) redirigent
            # ici : sans ce message, la personne voyait son fichier ne pas
            # apparaitre sans savoir pourquoi, et l'explication surgissait
            # plus tard sur une autre page.
            "flash": pop_flash(request),
        },
    )


@app.post("/tasks/{task_id}/edit")
async def task_update(
    task_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    form = await request.form()
    status = form.get("status") or STATUS_TODO
    # 3.8 : la fiche a deux boutons. « Enregistrer » (avec rester=1) revient
    # sur la fiche ; « Marquer terminee » (finish=1) enregistre les
    # modifications ET termine la tache, en une seule fois.
    terminer = form.get("finish") == "1"
    rester = form.get("rester") == "1"
    if terminer:
        status = STATUS_DONE

    task = db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if task is None:
        return RedirectResponse("/tasks", status_code=303)

    new_deadline = parse_deadline(form.get("deadline"))
    if new_deadline != task.deadline:
        task.reminder_sent_at = None  # nouvelle echeance = nouveau cycle de rappels

    category = get_or_create_category(
        db, user, form.get("category_id"), form.get("new_category")
    )
    task.title = une_ligne(form.get("title"), 300)
    task.notes = (form.get("notes") or "").strip()
    task.category_id = category.id if category else None
    task.deadline = new_deadline
    task.estimated_minutes = duration_from_form(form, "estimated_minutes")
    # 3.8 : la fiche n'envoie la duree reelle qu'au moment de terminer (ou
    # pour une tache deja terminee). Champ absent = on n'y touche pas : sinon
    # chaque « Enregistrer » effacait la duree calculee par le chronometre.
    if "actual_minutes" in form:
        task.actual_minutes = duration_from_form(form, "actual_minutes")
    task.priority = parse_int(form.get("priority")) or 2
    apply_attributes(db, task, category, form)
    apply_reminder_settings(task, form)
    apply_repeat_settings(task, form)

    suivante = None
    vient_de_finir = status == STATUS_DONE and task.status != STATUS_DONE
    if vient_de_finir:
        # Un chronometre qui tourne sur CETTE tache s'arrete : le temps passe
        # compte jusqu'ici, pas jusqu'a ce qu'on pense a l'arreter.
        en_cours = running_entry(db, user)
        if en_cours is not None and en_cours.task_id == task.id:
            en_cours.ended_at = datetime.now()
        # Sans duree reelle donnee : le temps chronometre, sinon l'estimation
        # (comme /complete : mieux que rien pour apprendre).
        if "actual_minutes" not in form or not task.actual_minutes:
            task.actual_minutes = task.tracked_minutes or task.actual_minutes or task.estimated_minutes
        task.completed_at = datetime.now()
        task.status = status
        suivante = spawn_next_occurrence(db, task)
    if status != STATUS_DONE:
        task.completed_at = None
    task.status = status

    db.commit()
    message = ""
    if vient_de_finir and terminer:
        message = t('« {0} » terminee : {1}.', task.title, fmt_minutes(task.actual_minutes))
    if suivante:
        message = (message + " " + t('Prochaine occurrence prevue le {0}.', fmt_date(suivante.deadline))).strip()
    if message:
        flash(request, message)
    if rester and not terminer:
        flash(request, t("Modifications enregistrees."))
        return RedirectResponse(f"/tasks/{task.id}/edit", status_code=303)
    return RedirectResponse("/tasks", status_code=303)


def spawn_next_occurrence(db: Session, task: Task) -> Task | None:
    """Cree l'occurrence suivante d'une tache recurrente.

    Le point de depart du calcul est un choix de fond, pas un detail :

      - depuis l'echeance prevue : le rythme reste regulier. Une sauvegarde
        mensuelle prevue le 1er reste le 1er, meme faite le 5.
      - depuis la date de realisation : l'intervalle est toujours respecte.
        Une vidange tous les 6 mois repart de la vidange effective.

    La nouvelle tache repart a zero : etapes decochees, duree reelle vide,
    compteur de rappels remis a plat. Elle herite en revanche des reglages
    (categorie, type, quantite, rappels, commande) et des etapes.
    """
    if not task.repeat_every_days:
        return None

    interval = timedelta(days=task.repeat_every_days)
    if task.repeat_from == REPEAT_FROM_COMPLETION or task.deadline is None:
        base = task.completed_at or datetime.now()
    else:
        base = task.deadline

    next_deadline = base + interval
    # Si la tache a ete faite tres en retard, l'echeance calculee peut deja
    # etre passee : on avance jusqu'a retomber dans le futur, sinon la
    # nouvelle occurrence naitrait deja en retard.
    now = datetime.now()
    while next_deadline < now:
        next_deadline += interval

    clone = Task(
        user_id=task.user_id,
        category_id=task.category_id,
        title=task.title,
        notes=task.notes,
        deadline=next_deadline,
        variant=task.variant,
        quantity=task.quantity,
        estimated_minutes=task.estimated_minutes,
        priority=task.priority,
        repeat_every_days=task.repeat_every_days,
        repeat_from=task.repeat_from,
        project_id=task.project_id,   # 3.0 : la suite reste dans le projet
        reminder_days_before=task.reminder_days_before,
        reminder_every_days=task.reminder_every_days,
        reminder_hour=task.reminder_hour,
        reminder_minute=task.reminder_minute,
    )
    for attribute in task.attributes:
        clone.attributes.append(
            TaskAttribute(field_id=attribute.field_id, value=attribute.value)
        )
    for step in task.subtasks:
        clone.subtasks.append(Subtask(label=step.label, position=step.position))

    # la tache close ne se repete plus : c'est le clone qui porte la suite
    task.repeat_every_days = None

    db.add(clone)
    return clone


@app.post("/tasks/{task_id}/snooze")
def task_snooze(
    task_id: int,
    request: Request,
    days: str = Form("1"),
    redirect_to: str = Form("/tasks"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Repousse l'echeance d'une tache de N jours.

    Le decalage part de l'echeance actuelle, sauf si elle est deja passee :
    dans ce cas il part d'aujourd'hui. Sinon, repousser trois fois une tache
    en retard de dix jours la laisserait dans le passe, et le bouton
    donnerait l'impression de ne rien faire.

    L'heure est conservee : une livraison prevue a 17 h reste a 17 h. Une
    tache sans echeance n'est pas concernee -- il n'y a rien a repousser.
    """
    task = _owned_task(db, user, task_id)
    if task is None or task.deadline is None:
        return RedirectResponse(safe_redirect(redirect_to), status_code=303)

    nombre = parse_int(days) or 1
    nombre = min(max(nombre, 1), 365)

    maintenant = datetime.now()
    depart = task.deadline if task.deadline > maintenant else datetime.combine(
        maintenant.date(), task.deadline.time()
    )
    task.deadline = depart + timedelta(days=nombre)

    # Le cycle de rappels repart de zero, comme pour toute modification
    # d'echeance : sinon la relance suivante tomberait sur l'ancien compte a
    # rebours et partirait immediatement.
    task.reminder_sent_at = None
    db.commit()

    flash(request, t('« {0} » repoussee au {1}.', task.title, fmt_date(task.deadline)))
    return RedirectResponse(safe_redirect(redirect_to), status_code=303)


@app.post("/tasks/{task_id}/move")
def task_move(
    task_id: int,
    request: Request,
    to_date: str = Form(...),
    to_time: str = Form(""),
    redirect_to: str = Form("/calendar"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Glisser-deposer (3.6) : pose une tache sur un autre jour.

    3.7.1 : avec `to_time` (HH:MM), envoye par static/dayview-move.js quand
    on fait glisser une tache vers le haut ou le bas dans la vue jour, c'est
    l'heure de l'echeance qui change (et le jour, si to_date differe). Une
    echeance deja passee est refusee, comme un jour passe.

    Envoye par static/move.js quand on lache une tache sur une case du
    Calendrier ou une ligne du « jour par jour » du Planning. C'est un vrai
    formulaire POST (jeton CSRF compris), pas un appel en arriere-plan : la
    page se recharge avec le message, comme apres « Appliquer ».

    Meme regle que les decalages proposes : on garde l'heure, seule la
    journee change, et le cycle de rappels repart de zero. Refuse : une tache
    terminee (rien a planifier), sans echeance (elle n'est sur aucun jour) ou
    un jour deja passe (ce serait la mettre en retard d'un geste maladroit).
    """
    retour = safe_redirect(redirect_to, "/calendar")
    task = _owned_task(db, user, task_id)
    if task is None or task.deadline is None or task.status == STATUS_DONE:
        return RedirectResponse(retour, status_code=303)

    try:
        cible = date.fromisoformat(to_date)
    except ValueError:
        return RedirectResponse(retour, status_code=303)

    if cible < date.today():
        flash(request, t("Impossible de deplacer une tache sur un jour deja passe."), "error")
        return RedirectResponse(retour, status_code=303)

    ancienne = task.deadline
    heure = ancienne.time()
    if to_time:
        try:
            heure = time.fromisoformat(to_time).replace(second=0, microsecond=0)
        except ValueError:
            return RedirectResponse(retour, status_code=303)
    nouvelle = datetime.combine(cible, heure)
    if nouvelle == ancienne.replace(second=0, microsecond=0):
        return RedirectResponse(retour, status_code=303)
    if to_time and nouvelle < datetime.now():
        flash(request, t("Impossible de deplacer une tache a une heure deja passee."), "error")
        return RedirectResponse(retour, status_code=303)

    task.deadline = nouvelle
    task.reminder_sent_at = None
    db.commit()

    if cible == ancienne.date():
        message = t('« {0} » : echeance deplacee de {1:%H:%M} a {2:%H:%M}.', task.title, ancienne, nouvelle)
    elif to_time:
        message = t('« {0} » deplacee au {1:%d/%m} a {1:%H:%M}.', task.title, nouvelle)
    else:
        message = t('« {0} » deplacee du {1:%d/%m} au {2:%d/%m}.', task.title, ancienne, cible)
    flash(request, message, link=f"/tasks/{task.id}/edit")
    return RedirectResponse(retour, status_code=303)


@app.post("/tasks/{task_id}/complete")
def task_complete(
    task_id: int,
    request: Request,
    actual_minutes: str = Form(""),
    redirect_to: str = Form("/tasks"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if task:
        task.status = STATUS_DONE
        task.completed_at = datetime.now()
        # sans saisie, on retient la duree estimee : mieux que rien pour l'apprentissage
        task.actual_minutes = parse_int(actual_minutes) or task.estimated_minutes
        suivante = spawn_next_occurrence(db, task)
        db.commit()
        if suivante:
            flash(
                request,
                t('Tache terminee. Prochaine occurrence prevue le {0}.', fmt_date(suivante.deadline)),
            )
    return RedirectResponse(safe_redirect(redirect_to), status_code=303)


@app.post("/tasks/{task_id}/reopen")
def task_reopen(
    task_id: int,
    redirect_to: str = Form("/tasks"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if task:
        task.status = STATUS_TODO
        task.completed_at = None
        db.commit()
    return RedirectResponse(safe_redirect(redirect_to), status_code=303)


@app.post("/tasks/{task_id}/delete")
def task_delete(
    task_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Supprime une tache, ses lignes en base ET ses fichiers sur le disque.

    La cascade SQL efface les pieces jointes de la table, mais les fichiers
    vivent dans `uploads/task_<id>` et personne ne les retire. Resultat : des
    documents restaient sur le serveur apres que leur proprietaire les a crus
    supprimes -- c'est une fuite de donnees, pas un simple gaspillage
    d'espace. Le dossier part donc explicitement, apres le commit : si la
    base refuse la suppression, les fichiers doivent rester.
    """
    task = db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if task:
        db.delete(task)
        db.commit()
        shutil.rmtree(upload_root() / f"task_{task_id}", ignore_errors=True)
        deletions.tache_supprimee(user.email, task_id)
    return RedirectResponse("/tasks", status_code=303)


# ---------------------------------------------------------------- calendrier


@app.get("/calendar")
def month_view(
    request: Request,
    year: int | None = Query(None),
    month: int | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    year = year or today.year
    month = month or today.month
    if not 1 <= month <= 12:
        year, month = today.year, today.month

    weeks = calmod.Calendar(firstweekday=0).monthdatescalendar(year, month)
    first_day, last_day = weeks[0][0], weeks[-1][-1]

    tasks = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(
                Task.user_id == user.id,
                Task.deadline.is_not(None),
                Task.deadline >= datetime.combine(first_day, datetime.min.time()),
                Task.deadline <= datetime.combine(last_day, datetime.max.time()),
            )
            .order_by(*ordre_taches())
        )
        .scalars()
        .all()
    )

    by_day: dict[date, list[Task]] = {}
    for task in tasks:
        by_day.setdefault(task.deadline.date(), []).append(task)

    # Activites hors travail. Elles ne sont pas des taches : elles ne
    # s'ajoutent pas a la charge, elles retirent du temps disponible. La
    # barre du bas compare donc la charge a une capacite deja amputee.
    activites = user_activities(db, user)
    creneaux = slots_between(activites, first_day, last_day)
    occupe = busy_minutes(activites, first_day, last_day)

    grid = []
    for week in weeks:
        row = []
        for day in week:
            items = by_day.get(day, [])
            minutes = sum(
                t.estimated_minutes or 0 for t in items if t.status != STATUS_DONE
            )
            capacity = capacity_on(user, day, occupe)
            row.append(
                {
                    "date": day,
                    "in_month": day.month == month,
                    "is_today": day == today,
                    "tasks": items,
                    "activities": creneaux.get(day, []),
                    "busy": occupe.get(day, 0),
                    "capacity": capacity,
                    "minutes": minutes,
                    "ratio": (
                        min(minutes / capacity, 1.0)
                        if capacity
                        else (1.0 if minutes else 0.0)
                    ),
                    "over": minutes > capacity,
                }
            )
        grid.append(row)

    prev_month = (date(year, month, 1) - timedelta(days=1))
    next_month = (date(year, month, 28) + timedelta(days=7))

    return templates.TemplateResponse(
        request, "calendar.html",
        {
            "user": user,
            "page": "calendar",
            "live": True,
            # 3.6 : message d'un glisser-deposer (avant, la page n'en montrait aucun)
            "flash": pop_flash(request),
            "today": date.today(),
            "grid": grid,
            "label": month_label(year, month),
            "prev": {"year": prev_month.year, "month": prev_month.month},
            "next": {"year": next_month.year, "month": next_month.month},
            "month_minutes": sum(
                c["minutes"] for row in grid for c in row if c["in_month"]
            ),
        },
    )


@app.get("/calendar/day/{jour}")
def day_view(
    jour: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Vue jour (3.6.1) : la journee sur une grille horaire, comme un agenda.

    On y arrive en cliquant sur un jour du Calendrier. Les taches sont posees
    sur la fenetre qui finit a leur echeance, les activites a leur vraie
    heure (voir app/dayview.py).
    """
    try:
        d = date.fromisoformat(jour)
    except ValueError:
        return RedirectResponse("/calendar", status_code=303)

    taches = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(
                Task.user_id == user.id,
                Task.deadline >= datetime.combine(d, datetime.min.time()),
                Task.deadline <= datetime.combine(d, datetime.max.time()),
            )
            .order_by(*ordre_taches())
        )
        .scalars()
        .all()
    )
    activites = user_activities(db, user)
    creneaux = slots_between(activites, d, d).get(d, [])
    occupe = busy_minutes(activites, d, d)
    capacite = capacity_on(user, d, occupe)
    charge = sum(t.estimated_minutes or 0 for t in taches if t.status != STATUS_DONE)

    journee = dayview.construire(taches, creneaux)
    # Liste « Au programme » : activites et taches melangees, dans l'ordre de
    # la journee (debut pour une activite, echeance pour une tache).
    programme = sorted(
        [{"kind": "activity", "heure": s.start_at.time(), "obj": s} for s in creneaux]
        + [{"kind": "task", "heure": t.deadline.time(), "obj": t} for t in taches],
        key=lambda x: (x["heure"], x["kind"] == "task"),
    )
    today = date.today()
    maintenant = None
    if d == today:
        m = datetime.now().hour * 60 + datetime.now().minute
        if journee.heure_debut * 60 <= m < journee.heure_fin * 60:
            maintenant = journee.position(m)

    return templates.TemplateResponse(
        request, "calendar_day.html",
        {
            "user": user,
            "page": "calendar",
            "live": True,
            "flash": pop_flash(request),
            "jour": d,
            "today": today,
            "journee": journee,
            "taches": taches,
            "creneaux": creneaux,
            "programme": programme,
            "capacite": capacite,
            "charge": charge,
            "occupe": occupe.get(d, 0),
            "ratio": min(charge / capacite, 1.0) if capacite else (1.0 if charge else 0.0),
            "depasse": charge > capacite,
            "maintenant": maintenant,
            "veille": d - timedelta(days=1),
            "lendemain": d + timedelta(days=1),
        },
    )


# ---------------------------------------------------------------- reglages


def journal_admin(user: User) -> list[dict]:
    """Onglet « Change log » des reglages : chaque version du CHANGELOG
    deploye, avec son resume « En bref » et son detail. Reserve au compte
    administrateur -- liste vide pour les autres, l'onglet n'est alors pas
    affiche du tout. Le contenu reste en francais : il est ecrit pour
    l'administrateur, pas pour les utilisateurs."""
    if not announcements.is_admin(user):
        return []
    return [
        {
            "version": v["version"],
            "date": v["date"],
            "bref": changelog.en_bref(v["body"]),
            "detail": changelog.detail(v["body"]),
        }
        for v in changelog.lire()
    ]


@app.get("/settings")
def settings_view(
    request: Request,
    saved: int = Query(0),
    retour: int = Query(0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "settings.html",
        {
            "user": user,
            "page": "settings",
            "categories": user_categories(db, user),
            "saved": bool(saved),
            **_contexte_jours_off(user),
            # Volontairement rien sur la configuration du serveur (SMTP,
            # inscriptions, cookies) : sur une instance partagee, ces valeurs
            # ne concernent que l'administrateur et exposeraient l'adresse et
            # l'identifiant du compte d'envoi a tout le monde.
            "flash": pop_flash(request),
            "task_counts": category_task_counts(db, user),
            "bias": estimation_bias(db, user.id),
            "role_labels": ROLE_LABELS,
            "themes": THEMES,
            "accents": ACCENTS,
            "storage": storage_info(db, user),
            "ip_diag": ip_diagnostic(request, user),
            "update_info": update_info(user),
            "candidatures_en_attente": (candidatures.nombre_en_attente(db)
                                        if announcements.is_admin(user) else 0),
            # Lien du mail de retour a J+21 : le formulaire arrive pre-rempli.
            "retour_prerempli": t(suivi.QUESTIONS_RETOUR) if retour else "",
            "journal": journal_admin(user),
            # rstrip : une BASE_URL saisie avec une barre finale donnerait
            # « .../ /feed/... », que certains agendas refusent silencieusement
            "ics_url": (
                f"{settings.base_url.rstrip('/')}/feed/{user.ics_token}.ics"
                if user.ics_token else None
            ),
        },
    )


# ------------------------------------------------ conges et jours feries (3.8.5)


def _contexte_jours_off(user: User) -> dict:
    """Ce qui s'affiche : periodes pas encore passees (et les annuelles), la
    fermeture de fin d'annee en cours ou a venir mise a part."""
    aujourdhui = date.today()
    visibles = [p for p in user.days_off if p.yearly or p.end >= aujourdhui]
    fermetures = [p for p in visibles if p.kind == "fermeture" and not p.yearly]
    return {
        "jours_off": [p for p in visibles if p.kind != "fermeture" or p.yearly],
        "fermeture": fermetures[0] if fermetures else None,
    }


def _lire_dates_off(form) -> tuple[date | None, date | None, str]:
    try:
        debut = date.fromisoformat((form.get("start") or "").strip())
    except ValueError:
        return None, None, t("Indique une date de debut.")
    brut = (form.get("end") or "").strip()
    try:
        fin = date.fromisoformat(brut) if brut else debut
    except ValueError:
        return None, None, t("La date de fin n'est pas valide.")
    if fin < debut:
        return None, None, t("La date de fin est avant la date de debut.")
    if (fin - debut).days > 366:
        return None, None, t("Une periode ne peut pas depasser un an.")
    return debut, fin, ""


@app.post("/settings/jours-off/options")
async def jours_off_options(request: Request, user: User = Depends(current_user),
                            db: Session = Depends(get_db)):
    form = await request.form()
    user.pause_mails_off = form.get("pause_mails_off") == "on"
    user.notify_days_off = form.get("notify_days_off") == "on"
    db.commit()
    flash(request, t("Reglages des conges enregistres."))
    return RedirectResponse("/settings#personnalisation", status_code=303)


@app.post("/settings/jours-off/ajouter")
async def jours_off_ajouter(request: Request, user: User = Depends(current_user),
                            db: Session = Depends(get_db)):
    form = await request.form()
    kind = form.get("kind") if form.get("kind") in ("conge", "ferie") else "conge"
    debut, fin, erreur = _lire_dates_off(form)
    if erreur:
        flash(request, erreur, "error")
        return RedirectResponse("/settings#personnalisation", status_code=303)
    if len(user.days_off) >= 200:
        flash(request, t("Trop de periodes enregistrees : supprime les anciennes."), "error")
        return RedirectResponse("/settings#personnalisation", status_code=303)
    yearly = form.get("yearly") == "1"
    if yearly and (fin - debut).days > 31:
        flash(request, t("Une periode annuelle ne peut pas depasser un mois."), "error")
        return RedirectResponse("/settings#personnalisation", status_code=303)
    db.add(DayOff(user_id=user.id, kind=kind, start=debut, end=fin, yearly=yearly,
                  label=(form.get("label") or "").strip()[:80]))
    db.commit()
    flash(request, t("Ajoute : ces jours ne recevront plus de travail."))
    return RedirectResponse("/settings#personnalisation", status_code=303)


@app.post("/settings/jours-off/fermeture")
async def jours_off_fermeture(request: Request, user: User = Depends(current_user),
                              db: Session = Depends(get_db)):
    """Une fermeture a la fois : la modifier remplace celle en cours ou a venir."""
    form = await request.form()
    debut, fin, erreur = _lire_dates_off(form)
    if erreur:
        flash(request, erreur, "error")
        return RedirectResponse("/settings#personnalisation", status_code=303)
    actuelle = _contexte_jours_off(user)["fermeture"]
    if actuelle is not None:
        actuelle.start, actuelle.end = debut, fin
    else:
        db.add(DayOff(user_id=user.id, kind="fermeture", start=debut, end=fin))
    db.commit()
    flash(request, t("Fermeture du bureau enregistree : du {0} au {1}.", fmt_day(debut), fmt_day(fin)))
    return RedirectResponse("/settings#personnalisation", status_code=303)


@app.post("/settings/jours-off/{off_id}/supprimer")
def jours_off_supprimer(off_id: int, request: Request, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    periode = db.get(DayOff, off_id)
    # Seulement les siennes : un identifiant d'un autre compte repond comme
    # un identifiant inexistant.
    if periode is None or periode.user_id != user.id:
        raise HTTPException(status_code=404)
    db.delete(periode)
    db.commit()
    flash(request, t("Periode supprimee."))
    return RedirectResponse("/settings#personnalisation", status_code=303)


@app.post("/settings")
def settings_save(
    request: Request,
    work_days: list[str] = Form([]),
    email_reminders: str = Form(""),
    reminder_days_before: str = Form("1"),
    reminder_every_days: str = Form("1"),
    reminder_every_days_custom: str = Form(""),
    reminder_time: str = Form("08:00"),
    digest_enabled: str = Form(""),
    digest_time: str = Form("09:00"),
    daily_capacity_minutes: str = Form("360"),
    theme: str = Form("auto"),
    accent: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # Apparence. Les deux valeurs sont verifiees contre les listes connues :
    # elles finissent dans un attribut HTML et une variable CSS, ou une
    # chaine libre venue d'un formulaire n'a rien a faire.
    if theme in {code for code, _ in THEMES}:
        user.theme = theme
    if accent in {code for code, _ in ACCENTS}:
        user.accent = accent

    user.email_reminders = email_reminders == "on"
    # reminder_days_before peut valoir 0 (le jour meme) : parse_int renvoie
    # None dans ce cas puisqu'il refuse les valeurs <= 0, d'ou le test explicite
    days_before = parse_int(reminder_days_before)
    user.reminder_days_before = 0 if reminder_days_before.strip() == "0" else min(days_before or 1, 365)

    frequency = reminder_every_days.strip()
    if frequency == "custom":
        frequency = reminder_every_days_custom
    user.reminder_every_days = min(max(parse_int(frequency) or 1, 1), 90)

    user.reminder_hour, user.reminder_minute = parse_time_of_day(reminder_time)

    # Recap du matin : reglage independant des rappels par tache. Couper les
    # rappels ne coupe pas le recap et inversement -- ce sont deux besoins
    # differents, « cette echeance approche » et « voila ta journee ».
    user.digest_enabled = digest_enabled == "on"
    user.digest_hour, user.digest_minute = parse_time_of_day(digest_time, (9, 0))

    user.daily_capacity_minutes = min(max(parse_int(daily_capacity_minutes) or 360, 30), 960)
    user.capacity_set_at = datetime.now()

    # Les cases cochees arrivent comme une liste de numeros de jour. Tout
    # decocher rendrait le planning inutilisable (aucune capacite nulle part) :
    # on retombe alors sur la semaine par defaut plutot que de bloquer.
    coches = {c for c in work_days if c in "0123456"}
    user.work_days = (
        "".join("1" if str(i) in coches else "0" for i in range(7))
        if coches
        else "1111110"
    )
    db.commit()
    return RedirectResponse("/settings?saved=1", status_code=303)


@app.get("/settings/export")
def export_data(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Archive ZIP contenant tout ce que le compte a produit.

    Deux raisons d'exister. La premiere est le droit d'acces : quelqu'un qui
    confie son agenda a un serveur chez quelqu'un d'autre doit pouvoir
    repartir avec. La seconde est plus terre a terre -- c'est le filet avant
    de cliquer sur « Supprimer mon compte ».

    Le JSON est lisible tel quel, sans outil : dates en clair, minutes en
    entiers, et les fichiers joints portent leur nom d'origine dans
    l'archive plutot que leur nom de stockage.

    Tout est assemble en memoire : a l'echelle d'un compte personnel, un ZIP
    tient largement, et un fichier temporaire sur le disque devrait etre
    nettoye ensuite -- une chose de plus a oublier.
    """
    def moment(valeur):
        return valeur.isoformat(sep=" ", timespec="minutes") if valeur else None

    taches = db.execute(
        select(Task)
        .options(
            joinedload(Task.category),
            selectinload(Task.subtasks),
            selectinload(Task.attachments),
            selectinload(Task.time_entries),
            selectinload(Task.attributes),
        )
        .where(Task.user_id == user.id)
        .order_by(Task.created_at)
    ).unique().scalars().all()

    donnees = {
        "export_du": moment(datetime.now()),
        "compte": {
            "email": user.email,
            "cree_le": moment(user.created_at),
            "capacite_minutes_par_jour": user.daily_capacity_minutes,
            "jours_travailles": user.work_days,
            "rappels_par_mail": user.email_reminders,
            "recap_du_matin": user.digest_enabled,
            "theme": user.theme,
            # 3.6 : comptes externes relies (droit d'acces).
            "comptes_relies": [
                {"fournisseur": i.provider, "adresse": i.email,
                 "relie_le": moment(i.created_at), "derniere_connexion": moment(i.last_used_at)}
                for i in user.identities
            ],
            "mot_de_passe_choisi": bool(user.has_password),
        },
        "categories": [
            {
                "nom": c.name,
                "couleur": c.color,
                "champs": [
                    {"libelle": f.label, "role": f.role, "options": f.choices}
                    for f in c.fields
                ],
            }
            for c in sorted(user.categories, key=lambda c: c.name)
        ],
        "taches": [
            {
                "intitule": t.title,
                "categorie": t.category.name if t.category else None,
                "statut": t.status,
                "priorite": t.priority,
                "echeance": moment(t.deadline),
                "duree_estimee_minutes": t.estimated_minutes,
                "duree_reelle_minutes": t.actual_minutes,
                "notes": t.notes,
                "creee_le": moment(t.created_at),
                "terminee_le": moment(t.completed_at),
                "informations": {a.field.label: a.value for a in t.attributes if a.field},
                "etapes": [
                    {"libelle": st.label, "faite": st.done} for st in t.subtasks
                ],
                "creneaux": [
                    {
                        "debut": moment(te.started_at),
                        "fin": moment(te.ended_at),
                        "minutes": te.minutes,
                        "note": te.note,
                    }
                    for te in t.time_entries
                ],
                "fichiers": [a.original_name for a in t.attachments],
                "projet": t.project.name if t.project else None,
            }
            for t in taches
        ],
        "activites": [
            {
                "intitule": a.title,
                "type": a.kind,
                "debut": moment(a.start_at),
                "duree_minutes": a.duration_minutes,
                "repetition": a.repeat_kind,
                "jours_de_repetition": a.repeat_weekdays,
                "fin_de_serie": a.repeat_until.isoformat() if a.repeat_until else None,
                "notes": a.notes,
            }
            for a in sorted(user.activities, key=lambda a: a.start_at)
        ],
        # 3.8.5 : conges, jours feries, fermeture du bureau.
        "jours_off": [
            {"type": d.kind, "debut": d.start.isoformat(), "fin": d.end.isoformat(),
             "libelle": d.label, "chaque_annee": d.yearly}
            for d in user.days_off
        ],
        # 3.0 : projets dont le compte fait partie. Seulement ce qui le
        # concerne : son role et le nom sous lequel les autres le voient --
        # pas les taches ni les noms des autres membres, qui sont a eux.
        "projets": [
            {
                "nom": p["projet"].name,
                "role": "proprietaire" if p["moi"].role == "owner" else "membre",
                "mon_nom_dans_le_projet": p["moi"].display_name,
                "rejoint_le": moment(p["moi"].joined_at),
            }
            for p in projets.mes_projets(db, user)
        ],
    }

    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "donnees.json",
            json.dumps(donnees, ensure_ascii=False, indent=2),
        )

        # Les fichiers joints repartent avec le reste : une archive qui ne
        # contiendrait que du JSON laisserait les documents sur le serveur.
        noms_pris: set[str] = set()
        for tache in taches:
            for piece in tache.attachments:
                chemin = upload_root() / f"task_{tache.id}" / piece.stored_name
                if not chemin.exists():
                    continue
                propre = une_ligne(Path(piece.original_name.replace("\\", "/")).name) or "fichier"
                nom = f"fichiers/{tache.id}-{propre}"
                # Deux pieces homonymes sur la meme tache ecraseraient l'une
                # l'autre dans l'archive.
                suffixe = 2
                while nom in noms_pris:
                    nom = f"fichiers/{tache.id}-{suffixe}-{propre}"
                    suffixe += 1
                noms_pris.add(nom)
                archive.write(chemin, nom)

    jour = datetime.now().strftime("%Y-%m-%d")
    return Response(
        content=tampon.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="taskflow-{jour}.zip"'
        },
    )


@app.post("/feedback")
def feedback_submit(
    request: Request,
    background: BackgroundTasks,
    message: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Enregistre un retour et le fait suivre a l'administrateur.

    Deux destinations pour une seule raison : le mail peut se perdre --
    serveur indisponible, ADMIN_EMAIL vide, message classe en indesirable --
    et un retour perdu est un retour qu'on ne saura jamais avoir recu. La
    ligne en base reste, consultable avec feedback.py.

    L'envoi part en tache de fond : la personne vient d'ecrire, elle doit
    voir sa confirmation tout de suite, pas apres le delai du serveur SMTP.
    """
    texte = message.strip()[:4000]
    if not texte:
        flash(request, t("Message vide : rien n'a ete envoye."), "error")
        return RedirectResponse("/settings", status_code=303)

    # Chaque envoi atterrit dans la boite admin : sans limite, un compte
    # pourrait la remplir en quelques secondes.
    attente = ratelimit.bloque("feedback", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/settings", status_code=303)
    ratelimit.compter("feedback", str(user.id))

    db.add(Feedback(user_id=user.id, email=user.email, message=texte))
    db.commit()

    destinataire = settings.admin_email.strip()
    if destinataire:
        corps = "\n".join([
            f"Retour de {user.email} :",
            "",
            texte,
            "",
            "--",
            "Répondre directement à cette adresse.",
            "Liste complète : cd /opt/taskflow && .venv/bin/python feedback.py",
        ])
        background.add_task(
            send_email, destinataire, f"Taskflow - retour de {user.email}", corps
        )

    flash(request, t('Merci, ton message est parti.'))
    return RedirectResponse("/settings", status_code=303)


@app.get("/welcome")
def welcome_page(request: Request, user: User = Depends(current_user)):
    """Presentation pleine page, servie a la premiere connexion.

    Elle a sa propre page plutot qu'un encart sur le tableau de bord : le
    tableau de bord d'un compte neuf est vide, et une explication coincee
    entre des cartes a zero donne l'impression que rien ne fonctionne. Ici,
    la page entiere sert a expliquer, et la visite guidee part de la.

    Elle reste accessible ensuite depuis les reglages.
    """
    return templates.TemplateResponse(
        request, "welcome.html",
        {
            "page": "welcome",
            "user": user,
            "features": FEATURES,
            "first_steps": FIRST_STEPS,
            "premiere_fois": user.onboarded_at is None,
            # 2.7 : la capacite est demandee ici tant qu'elle n'a pas ete
            # revue, et l'ajout rapide permet de creer une tache sans quitter
            # la page (le message de confirmation s'affiche ici).
            "capacite_a_revoir": user.capacity_set_at is None,
            "heures": [h / 2 for h in range(2, 25)],
            "flash": pop_flash(request),
        },
    )


@app.post("/onboarding/capacite")
async def onboarding_capacity(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Reponse a « combien d'heures travailles-tu par jour, et quels jours ? »
    posee sur la page d'accueil. Sans elle, le planning part de 6 h du lundi
    au samedi, et le chiffre de capacite affiche tombe du ciel."""
    form = await request.form()
    try:
        heures = float(str(form.get("hours", "6")).replace(",", "."))
    except ValueError:
        heures = 6.0
    user.daily_capacity_minutes = int(min(max(round(heures * 2) * 30, 30), 960))
    coches = {c for c in form.getlist("work_days") if c in "0123456"}
    if coches:
        user.work_days = "".join("1" if str(i) in coches else "0" for i in range(7))
    user.capacity_set_at = datetime.now()
    db.commit()
    flash(request, t("C'est note : {0} par jour, {1} jour(s) par semaine. Modifiable a tout moment dans les reglages.",
                     fmt_minutes(user.daily_capacity_minutes), user.work_days.count("1")))
    return RedirectResponse("/welcome", status_code=303)


@app.post("/onboarding/dismiss")
def onboarding_dismiss(
    request: Request,
    tour: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Referme la presentation d'accueil. Reversible depuis les reglages.

    tour=1 : le bouton « Faire la visite guidee » passe aussi par ici. La
    visite commence sur le tableau de bord ; tant que la presentation n'est
    pas refermee, le tableau de bord renvoie vers /welcome, et la visite
    repartait vers le tableau de bord -- boucle de rechargement sans fin.
    On referme donc d'abord, puis tour.js demarre la visite en voyant ?tour=1.
    """
    user.onboarded_at = datetime.now()
    db.commit()
    return RedirectResponse("/?tour=1" if tour == "1" else "/", status_code=303)


@app.post("/settings/delete-account")
def delete_account(
    request: Request,
    password: str = Form(""),
    confirm: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Suppression definitive du compte et de tout ce qu'il contient.

    Deux verrous, et pas un de plus : le mot de passe (une session laissee
    ouverte sur un poste partage ne doit pas suffire) et un mot a recopier
    (contre le clic reflexe). Au-dela, on empile des obstacles sans rien
    protéger de neuf.

    Les fichiers joints vivent sur le disque et non en base : la cascade SQL
    efface leurs metadonnees mais laisserait les fichiers derriere elle. On
    les retire donc explicitement, avant la suppression -- une fois les lignes
    parties, plus rien ne dit ou ils etaient.
    """
    if not verify_password(password, user.password_hash):
        flash(request, t("Mot de passe incorrect : le compte n'a pas ete supprime."),
              "error")
        return RedirectResponse("/settings", status_code=303)

    if confirm.strip().upper() not in ("SUPPRIMER", "DELETE"):
        flash(request, t('Recopie le mot SUPPRIMER pour confirmer.'), "error")
        return RedirectResponse("/settings", status_code=303)

    adresse = user.email
    # 3.0 : avant tout, les projets partages -- les taches en cours confiees
    # par d'autres leur reviennent, sans les notes ni les fichiers.
    projets.avant_suppression_compte(db, user)
    dossiers = [
        upload_root() / f"task_{task.id}"
        for task in db.execute(
            select(Task).where(Task.user_id == user.id)
        ).scalars()
    ]

    db.delete(user)      # cascade : taches, categories, activites, creneaux
    db.commit()
    importer.oublier(user.id)   # fichiers d'import en attente d'apercu
    deletions.compte_supprime(adresse, motif="demande")

    for dossier in dossiers:
        shutil.rmtree(dossier, ignore_errors=True)

    logout_user(request)
    log.info("Compte supprime : %s", adresse)
    return RedirectResponse("/login", status_code=303)


@app.post("/settings/send-welcome")
def send_welcome_again(
    request: Request,
    user: User = Depends(current_user),
):
    """Renvoie le mail de presentation a la demande.

    Le mail d'origine part a l'inscription. Si le serveur mail n'etait pas
    encore configure ce jour-la -- le cas de tout compte cree avant que
    l'administrateur ne renseigne SMTP_HOST -- il a ete ecrit dans les logs
    et perdu. Sans ce bouton, la seule facon de le recuperer serait de
    supprimer son compte et de le recreer, ce qui est absurde.
    """
    attente = ratelimit.bloque("welcome_resend", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/settings", status_code=303)
    ratelimit.compter("welcome_resend", str(user.id))
    sujet, corps = build_welcome_message(user, settings.base_url)
    succes, detail = send_email(user.email, sujet, corps)
    if succes:
        flash(request, t('Presentation envoyee a {0}.', user.email))
    else:
        log.warning("Presentation non envoyee a %s : %s", user.email, detail)
        flash(request, t("L'envoi a echoue. Previens la personne qui heberge le service."), "error")
    return RedirectResponse("/settings", status_code=303)


@app.post("/settings/show-onboarding")
def onboarding_reset(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    user.onboarded_at = None
    db.commit()
    return RedirectResponse("/welcome", status_code=303)


@app.post("/settings/password")
def change_password(
    request: Request,
    background: BackgroundTasks,
    current: str = Form(...),
    new: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # Avant cette version, un mot de passe actuel faux ne changeait rien...
    # mais la page affichait quand meme « enregistre ». Chaque cas a
    # maintenant son message.
    if not verify_password(current, user.password_hash):
        flash(request, t("Mot de passe actuel incorrect : rien n'a ete change."), "error")
        return RedirectResponse("/settings#compte", status_code=303)
    if len(new) < 8:
        flash(request, t('Le nouveau mot de passe doit faire au moins 8 caracteres.'), "error")
        return RedirectResponse("/settings#compte", status_code=303)

    user.password_hash = hash_password(new)
    # Les autres appareils sont deconnectes ; celui-ci reste connecte.
    end_all_sessions(request, user)
    db.commit()
    with i18n.en_langue(user.lang):
        sujet, corps = t("Taskflow : ton mot de passe a ete change"), tm(MAIL_MDP_CHANGE, lien=lien_forgot())
    background.add_task(_send_quiet, user.email, sujet, corps)
    flash(request, t('Mot de passe change. Tes autres appareils ont ete deconnectes.'))
    return RedirectResponse("/settings#compte", status_code=303)


@app.post("/settings/logout-everywhere")
def logout_everywhere(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    end_all_sessions(request, user)
    db.commit()
    log.info("Deconnexion generale demandee par le compte %s", user.id)
    flash(request, t('Tous tes autres appareils ont ete deconnectes.'))
    return RedirectResponse("/settings#compte", status_code=303)


@app.post("/settings/email")
def change_email_request(
    request: Request,
    background: BackgroundTasks,
    new_email: str = Form(""),
    password: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Demande de changement d'adresse : rien ne change avant le clic.

    Le lien part vers la NOUVELLE adresse, pour prouver qu'elle existe et
    qu'elle appartient bien a la personne. Si l'adresse est deja prise, la
    reponse est la meme mais aucun mail ne part : les reglages ne doivent
    pas servir a tester qui est inscrit.
    """
    nouvelle = new_email.strip().lower()
    if not verify_password(password, user.password_hash):
        flash(request, t("Mot de passe incorrect : l'adresse n'a pas ete changee."), "error")
        return RedirectResponse("/settings#compte", status_code=303)
    if not email_valide(nouvelle):
        flash(request, t('Cette adresse ne semble pas valide.'), "error")
        return RedirectResponse("/settings#compte", status_code=303)
    if nouvelle == user.email:
        flash(request, t("C'est deja ton adresse actuelle."), "error")
        return RedirectResponse("/settings#compte", status_code=303)

    attente = ratelimit.bloque("email_change", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/settings#compte", status_code=303)
    ratelimit.compter("email_change", str(user.id))

    prise = db.execute(select(User.id).where(User.email == nouvelle)).first() is not None
    if not prise:
        # Dans la langue du compte, pas celle de la page.
        with i18n.en_langue(user.lang):
            sujet, corps = verification.build_email_change_message(user, user.email, nouvelle)
        background.add_task(_send_quiet, nouvelle, sujet, corps)
    flash(request, t("Un lien de confirmation part vers {0}. Ton adresse changera quand tu l'auras ouvert (valable 24 heures).", nouvelle))
    return RedirectResponse("/settings#compte", status_code=303)


@app.get("/settings/email/confirm/{token}")
def change_email_confirm(
    token: str,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    def refus(message: str):
        return templates.TemplateResponse(
            request, "login.html",
            {"mode": "login", "allow_registration": settings.allow_registration, "error": message},
            status_code=400,
        )

    etat, data = verification.read_email_token(token)
    if etat == "expire":
        return refus(t('Ce lien a expire (24 heures). Refais la demande depuis tes reglages.'))
    if etat != "ok":
        return refus(t('Lien de confirmation invalide.'))
    user = db.get(User, data["uid"])
    if user is None or user.email != data["old"] or data.get("g") != verification.etat_compte(user):
        return refus(t("Ce lien ne correspond plus a ce compte : l'adresse a deja ete changee."))
    nouvelle = data["new"]
    if db.execute(select(User.id).where(User.email == nouvelle)).first() is not None:
        return refus(t('Cette adresse est deja utilisee par un autre compte.'))

    ancienne = user.email
    user.email = nouvelle
    user.email_verified_at = datetime.now()
    # Nouvelle adresse de connexion : les autres appareils sont deconnectes,
    # comme apres un changement de mot de passe.
    meme_session = request.session.get("user_id") == user.id and session_valide(request, user)
    end_all_sessions(request if meme_session else None, user)
    db.commit()
    log.info("Adresse du compte %s changee", user.id)

    # L'ancienne adresse est prevenue : si le changement n'est pas voulu, son
    # proprietaire est le premier a devoir le savoir.
    with i18n.en_langue(user.lang):
        sujet = t("Taskflow : ton adresse de connexion a change")
        corps = tm(MAIL_ADRESSE_CHANGEE, nouvelle=verification.masquer(nouvelle))
    background.add_task(_send_quiet, ancienne, sujet, corps)

    if meme_session:
        flash(request, t('Adresse changee : tu te connectes maintenant avec {0}.', nouvelle))
        return RedirectResponse("/settings#compte", status_code=303)
    return templates.TemplateResponse(
        request, "login.html",
        {"mode": "login", "allow_registration": settings.allow_registration,
         "info": t('Adresse confirmee. Connecte-toi avec {0}.', nouvelle)},
    )


@app.post("/settings/test-mail")
def test_mail(request: Request, user: User = Depends(current_user)):
    """Envoie un mail de verification a l'adresse de connexion du compte.

    Le detail technique de l'echec (serveur, identifiant, cause exacte) part
    dans les logs et non a l'ecran : il nomme le compte d'envoi, qui ne
    regarde pas les utilisateurs. Eux ont besoin de savoir si c'est arrive,
    pas pourquoi le port 587 refuse la connexion.
    """
    attente = ratelimit.bloque("test_mail", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return RedirectResponse("/settings", status_code=303)
    ratelimit.compter("test_mail", str(user.id))
    success, detail = send_email(
        user.email,
        t("Taskflow : test d'envoi"),
        t("Si tu lis ce message, les rappels arriveront bien sur cette adresse."),
    )
    if success:
        flash(
            request,
            t('Mail de test envoye a {0}. Pense a regarder les indesirables.', user.email),
        )
    else:
        log.warning("Mail de test non envoye a %s : %s", user.email, detail)
        flash(
            request,
            t("L'envoi a echoue. Previens la personne qui heberge le service."),
            "error",
        )
    return RedirectResponse("/settings", status_code=303)


@app.post("/settings/run-reminders")
def force_reminders(request: Request, user: User = Depends(current_user)):
    # force=True : on ignore l'heure d'envoi, sinon ce bouton ne servirait a
    # rien en dehors du creneau reglé
    sent = run_reminders(force=True, user_id=user.id)
    if sent:
        flash(request, t('{0} rappel(s) envoye(s).', sent))
    else:
        flash(
            request,
            t("Aucun rappel a envoyer : soit aucune echeance n'entre dans ta fenetre de rappel, soit la derniere relance est trop recente pour la frequence choisie. Cree une tache avec une echeance proche pour tester."),
            "info",
        )
    return RedirectResponse("/settings", status_code=303)


@app.post("/settings/run-digest")
def force_digest(request: Request, user: User = Depends(current_user)):
    """Envoie le recap tout de suite, sans attendre l'heure reglee.

    La regle « un seul par jour » reste appliquee : sans elle, ce bouton
    permettrait de s'envoyer vingt mails d'affilee. Si le recap du jour est
    deja parti, on le dit plutot que de ne rien faire en silence.
    """
    sent = run_digests(force=True, user_id=user.id)
    if sent:
        flash(request, t('Recap envoye.'))
    else:
        flash(
            request,
            t('Aucun recap envoye : soit celui du jour est deja parti, soit la journee est vide (ni tache, ni activite), soit le recap est desactive ci-dessus.'),
            "info",
        )
    return RedirectResponse("/settings", status_code=303)


# ---------------------------------------------------------------- categories


def category_task_counts(db: Session, user: User) -> dict[int, int]:
    rows = db.execute(
        select(Task.category_id, func.count(Task.id))
        .where(Task.user_id == user.id, Task.category_id.is_not(None))
        .group_by(Task.category_id)
    ).all()
    return {cid: count for cid, count in rows}


@app.post("/categories/new")
def category_create(
    request: Request,
    name: str = Form(...),
    color: str = Form("#2F6F62"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    name = name.strip()
    if not name:
        flash(request, t('Le nom ne peut pas etre vide.'), "error")
        return RedirectResponse("/settings", status_code=303)

    exists = db.execute(
        select(Category).where(
            Category.user_id == user.id, func.lower(Category.name) == name.lower()
        )
    ).scalar_one_or_none()
    if exists:
        flash(request, t('La categorie "{0}" existe deja.', name), "error")
        return RedirectResponse("/settings", status_code=303)

    db.add(Category(user_id=user.id, name=name, color=color))
    db.commit()
    flash(request, t('Categorie "{0}" creee.', name))
    return RedirectResponse("/settings", status_code=303)


@app.post("/categories/{category_id}/edit")
def category_update(
    category_id: int,
    request: Request,
    name: str = Form(...),
    color: str = Form("#2F6F62"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    category = db.execute(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return RedirectResponse("/settings", status_code=303)

    name = name.strip()
    if not name:
        flash(request, t('Le nom ne peut pas etre vide.'), "error")
        return RedirectResponse("/settings", status_code=303)

    clash = db.execute(
        select(Category).where(
            Category.user_id == user.id,
            func.lower(Category.name) == name.lower(),
            Category.id != category.id,
        )
    ).scalar_one_or_none()
    if clash:
        flash(request, t('Une autre categorie s\'appelle deja "{0}".', name), "error")
        return RedirectResponse("/settings", status_code=303)

    old = category.name
    category.name = name
    category.color = color
    db.commit()
    # renommer ne casse rien : les taches pointent sur l'id, pas sur le nom,
    # donc l'historique d'estimation est conserve
    if old != name:
        flash(request, t('Categorie renommee : {0} devient {1}.', old, name))
    else:
        flash(request, t('Categorie {0} mise a jour.', name))
    return RedirectResponse("/settings", status_code=303)


@app.post("/categories/{category_id}/delete")
def category_delete(
    category_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    category = db.execute(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return RedirectResponse("/settings", status_code=303)

    name = category.name
    moved = db.execute(
        select(func.count(Task.id)).where(
            Task.user_id == user.id, Task.category_id == category.id
        )
    ).scalar_one()

    # les taches ne sont pas supprimees, elles repassent "sans categorie"
    db.execute(
        update(Task)
        .where(Task.user_id == user.id, Task.category_id == category.id)
        .values(category_id=None)
    )
    db.delete(category)
    db.commit()

    if moved:
        flash(request, t('Categorie "{0}" supprimee. {1} tache(s) sont passees sans categorie.', name, moved))
    else:
        flash(request, t('Categorie "{0}" supprimee.', name))
    return RedirectResponse("/settings", status_code=303)


# ------------------------------------------------- champs des categories


def _owned_field(db: Session, user: User, field_id: int) -> CategoryField | None:
    """Recupere un champ en verifiant qu'il appartient bien a l'utilisateur."""
    return db.execute(
        select(CategoryField)
        .join(Category, Category.id == CategoryField.category_id)
        .where(CategoryField.id == field_id, Category.user_id == user.id)
    ).scalar_one_or_none()


@app.post("/categories/{category_id}/fields/new")
def field_create(
    category_id: int,
    request: Request,
    label: str = Form(...),
    role: str = Form("info"),
    options: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    category = db.execute(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    ).scalar_one_or_none()
    if category is None:
        return RedirectResponse("/settings", status_code=303)

    label = label.strip()
    if not label:
        flash(request, t('Le nom du champ ne peut pas etre vide.'), "error")
        return RedirectResponse("/settings", status_code=303)

    if role not in ROLES:
        role = "info"

    # un seul champ "type" et un seul champ "quantite" par categorie :
    # au-dela, l'estimateur ne saurait pas lequel utiliser comme reference
    if role in (ROLE_VARIANT, ROLE_QUANTITY):
        clash = next((f for f in category.fields if f.role == role), None)
        if clash:
            flash(
                request,
                t("« {0} » a deja un champ de ce role : « {1} ». Change son role ou supprime-le d'abord.", category.name, clash.label),
                "error",
            )
            return RedirectResponse("/settings", status_code=303)

    category.fields.append(
        CategoryField(
            label=label,
            role=role,
            options=normalize_options(options),
            position=len(category.fields),
        )
    )
    db.commit()
    flash(request, t('Champ « {0} » ajoute a « {1} ».', label, category.name))
    return RedirectResponse("/settings", status_code=303)


@app.post("/fields/{field_id}/edit")
def field_update(
    field_id: int,
    request: Request,
    label: str = Form(...),
    role: str = Form("info"),
    options: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    field = _owned_field(db, user, field_id)
    if field is None:
        return RedirectResponse("/settings", status_code=303)

    label = label.strip()
    if not label:
        flash(request, t('Le nom du champ ne peut pas etre vide.'), "error")
        return RedirectResponse("/settings", status_code=303)

    field.label = label
    field.role = role if role in ROLES else "info"
    field.options = normalize_options(options)
    db.commit()
    flash(request, t('Champ « {0} » mis a jour.', label))
    return RedirectResponse("/settings", status_code=303)


@app.post("/fields/{field_id}/delete")
def field_delete(
    field_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    field = _owned_field(db, user, field_id)
    if field is None:
        return RedirectResponse("/settings", status_code=303)

    label = field.label
    db.delete(field)  # les valeurs saisies sur les taches partent en cascade
    db.commit()
    flash(request, t('Champ « {0} » supprime.', label))
    return RedirectResponse("/settings", status_code=303)


# ------------------------------------------------------------- sous-etapes


def _owned_task(db: Session, user: User, task_id: int) -> Task | None:
    return db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user.id)
    ).scalar_one_or_none()


@app.post("/tasks/{task_id}/subtasks/new")
def subtask_create(
    task_id: int,
    label: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = _owned_task(db, user, task_id)
    if task is None:
        return RedirectResponse("/tasks", status_code=303)

    # une saisie multi-lignes cree une etape par ligne : coller une gamme de
    # etapes d'un coup plutot que de valider six fois
    for line in label.splitlines():
        texte = line.strip()
        if texte:
            task.subtasks.append(
                Subtask(label=texte[:200], position=len(task.subtasks))
            )
    db.commit()
    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)


@app.post("/subtasks/{subtask_id}/toggle")
def subtask_toggle(
    subtask_id: int,
    redirect_to: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    step = db.execute(
        select(Subtask)
        .join(Task, Task.id == Subtask.task_id)
        .where(Subtask.id == subtask_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if step is None:
        return RedirectResponse("/tasks", status_code=303)

    step.done = not step.done
    db.commit()
    return RedirectResponse(
        safe_redirect(redirect_to, f"/tasks/{step.task_id}/edit"), status_code=303
    )


@app.post("/subtasks/{subtask_id}/move")
def subtask_move(
    subtask_id: int,
    direction: str = Form("up"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Deplace une etape d'un cran.

    L'ordre compte dans une suite d'etapes : une etape ajoutee apres coup
    arrive en bas de liste alors qu'elle intervient au milieu. On echange les
    positions avec la voisine plutot que de tout renumeroter.
    """
    step = db.execute(
        select(Subtask)
        .join(Task, Task.id == Subtask.task_id)
        .where(Subtask.id == subtask_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if step is None:
        return RedirectResponse("/tasks", status_code=303)

    task = db.get(Task, step.task_id)
    ordered = list(task.subtasks)
    index = ordered.index(step)
    cible = index - 1 if direction == "up" else index + 1

    if 0 <= cible < len(ordered):
        # les positions peuvent etre egales ou incoherentes sur d'anciennes
        # donnees : on les renumerote apres l'echange pour repartir sain
        ordered[index], ordered[cible] = ordered[cible], ordered[index]
        for position, item in enumerate(ordered):
            item.position = position
        db.commit()

    return RedirectResponse(f"/tasks/{step.task_id}/edit", status_code=303)


@app.post("/subtasks/{subtask_id}/delete")
def subtask_delete(
    subtask_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    step = db.execute(
        select(Subtask)
        .join(Task, Task.id == Subtask.task_id)
        .where(Subtask.id == subtask_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if step is None:
        return RedirectResponse("/tasks", status_code=303)

    task_id = step.task_id
    db.delete(step)
    db.commit()
    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)


# ---------------------------------------------------------- pieces jointes

# Types acceptes. La liste est volontairement courte : accepter n'importe quel
# fichier ouvrirait la porte au depot de scripts servis ensuite par le serveur.
ALLOWED_UPLOAD_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/heic": ".heic",
    "application/pdf": ".pdf",
}


def upload_root() -> Path:
    root = Path(settings.upload_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def storage_used(db: Session, user: User) -> int:
    """Octets occupes par les pieces jointes de ce compte.

    Calcule depuis la base (size_bytes) plutot qu'en parcourant le disque :
    une requete au lieu d'un stat() par fichier, et la base est la source
    qui fait foi pour ce que le compte « possede ».
    """
    return db.execute(
        select(func.coalesce(func.sum(Attachment.size_bytes), 0))
        .join(Task, Task.id == Attachment.task_id)
        .where(Task.user_id == user.id)
    ).scalar_one()


def update_info(user: User) -> dict | None:
    """Version installee et mise a jour en attente, pour la carte admin."""
    if not announcements.is_admin(user):
        return None
    plus_recentes = [a for a in updater.archives() if a["rank"] == "newer"]
    gh = updater.release_github()
    nouvelle = plus_recentes[0]["version"] if plus_recentes else None
    if gh["newer"] and (nouvelle is None or changelog.cle(gh["release"]["version"]) > changelog.cle(nouvelle)):
        nouvelle = gh["release"]["version"]
    return {
        "installed": updater.version_installee(),
        "newer": nouvelle,
    }


def ip_diagnostic(request: Request, user: User) -> dict | None:
    """Ce que Taskflow voit de l'adresse du visiteur -- pour l'admin seul.

    Sert a verifier le montage du tunnel sans rien journaliser : l'admin
    voit SA propre adresse, telle que le serveur la comprend, au moment ou
    il ouvre la page. Rien n'est ecrit nulle part. Les autres comptes n'ont
    pas ce bloc : l'adresse interne du tunnel ne les regarde pas.
    """
    if not announcements.is_admin(user):
        return None
    ip, source = ratelimit.resolve_ip(request)
    return {
        "ip": ip,
        "source": source,
        "peer": request.client.host if request.client else "?",
        "header": settings.client_ip_header,
        "header_present": bool(
            settings.client_ip_header
            and request.headers.get(settings.client_ip_header)
        ),
        "limits_by_ip": source != "interne",
    }


def storage_info(db: Session, user: User) -> dict:
    """Espace utilise, pour l'affichage dans les reglages."""
    used = storage_used(db, user)
    quota = settings.user_quota_mb * 1024 * 1024
    return {
        "used_mb": round(used / (1024 * 1024), 1),
        "quota_mb": settings.user_quota_mb,
        "percent": min(100, round(used * 100 / quota)) if quota else 0,
    }


def espace_service_restant(db: Session, dossier: Path | None = None) -> int | None:
    """Octets encore permis pour l'instance entiere, None sans plafond.

    Le plus petit de : STORAGE_TOTAL_MB moins le total des pieces jointes, et
    l'espace libre du disque moins MIN_FREE_DISK_MB."""
    restes = []
    if settings.storage_total_mb > 0:
        total = db.execute(select(func.coalesce(func.sum(Attachment.size_bytes), 0))).scalar_one()
        restes.append(settings.storage_total_mb * 1024 * 1024 - int(total))
    if settings.min_free_disk_mb > 0:
        try:
            libre = shutil.disk_usage(dossier or upload_root()).free
            restes.append(libre - settings.min_free_disk_mb * 1024 * 1024)
        except OSError:
            pass
    return min(restes) if restes else None


_VERROUS_ENVOI: dict[int, "asyncio.Lock"] = {}


def _verrou_envoi(user_id: int):
    import asyncio
    verrou = _VERROUS_ENVOI.get(user_id)
    if verrou is None:
        verrou = _VERROUS_ENVOI[user_id] = asyncio.Lock()
    return verrou


@app.post("/tasks/{task_id}/attachments")
async def attachment_upload(
    task_id: int,
    request: Request,
    upload: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = _owned_task(db, user, task_id)
    if task is None:
        return RedirectResponse("/tasks", status_code=303)

    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_UPLOAD_TYPES:
        flash(
            request,
            t('Format refuse. Formats acceptes : JPG, PNG, WEBP, GIF, HEIC, PDF.'),
            "error",
        )
        return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)

    # Nom de fichier tire au sort : le nom d'origine n'est jamais utilise sur
    # le disque. Il pourrait contenir « ../ » et faire ecrire ailleurs.
    extension = ALLOWED_UPLOAD_TYPES[content_type]
    stored_name = f"{uuid.uuid4().hex}{extension}"
    folder = upload_root() / f"task_{task_id}"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / stored_name

    # Verrou par compte : deux envois simultanes du meme compte passent l'un
    # apres l'autre, sinon chacun verrait le meme espace restant et ils
    # pourraient ensemble depasser le quota.
    async with _verrou_envoi(user.id):
        # Deux plafonds : la taille d'UN fichier, et l'espace restant sur le
        # compte. Le plus petit des deux s'applique, et le message dit lequel a
        # ete atteint -- « fichier trop gros » quand c'est le quota qui bloque
        # enverrait la personne compresser une photo pour rien.
        limit_file = settings.max_upload_mb * 1024 * 1024
        if settings.user_quota_mb > 0:
            remaining = settings.user_quota_mb * 1024 * 1024 - storage_used(db, user)
        else:
            remaining = None
        msg_quota = t(
            "Espace plein : ton compte est limite a {0} Mo de pieces jointes. "
            "Supprime des fichiers dont tu n'as plus besoin.", settings.user_quota_mb
        )
        if remaining is not None and remaining <= 0:
            flash(request, msg_quota, "error")
            return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)
        # Plafonds de l'instance : espace total des pieces jointes, et espace
        # libre a laisser sur le disque. Ils protegent tout le monde contre
        # l'ensemble des comptes, la ou le quota protege contre un seul.
        service = espace_service_restant(db, folder)
        msg_service = t("Espace de stockage du service plein : impossible d'ajouter "
                        "des fichiers pour le moment. Previens la personne qui heberge le service.")
        if service is not None and service <= 0:
            log.warning("Envoi refuse : plafond de stockage de l'instance atteint")
            flash(request, msg_service, "error")
            return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)
        if service is not None and (remaining is None or service < remaining):
            remaining, msg_quota = service, msg_service

        limit = limit_file if remaining is None else min(limit_file, remaining)
        written = 0
        with destination.open("wb") as out:
            while chunk := await upload.read(1024 * 256):
                written += len(chunk)
                if written > limit:
                    out.close()
                    destination.unlink(missing_ok=True)
                    trop_gros = written > limit_file
                    flash(
                        request,
                        t("Fichier trop volumineux (maximum {0} Mo).", settings.max_upload_mb)
                        if trop_gros else msg_quota,
                        "error",
                    )
                    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)
                out.write(chunk)

        db.add(
            Attachment(
                task_id=task_id,
                stored_name=stored_name,
                # Nom affiche seulement : sans dossier ni caractere de controle.
                original_name=(une_ligne(Path((upload.filename or "").replace("\\", "/")).name) or "fichier")[:255],
                content_type=content_type,
                size_bytes=written,
            )
        )
        db.commit()
    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)


@app.get("/attachments/{attachment_id}")
def attachment_download(
    attachment_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    attachment = db.execute(
        select(Attachment)
        .join(Task, Task.id == Attachment.task_id)
        .where(Attachment.id == attachment_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if attachment is None:
        return RedirectResponse("/tasks", status_code=303)

    path = upload_root() / f"task_{attachment.task_id}" / attachment.stored_name
    if not path.exists():
        return PlainTextResponse(t("Fichier introuvable sur le disque."), status_code=404)

    return FileResponse(
        path,
        media_type=attachment.content_type or "application/octet-stream",
        filename=attachment.original_name,
        # Ceinture et bretelles : meme ouvert dans un onglet, un fichier joint
        # ne peut executer aucun script dans le domaine de Taskflow.
        headers={"Content-Security-Policy": "sandbox; default-src 'none'"},
    )


@app.post("/attachments/{attachment_id}/delete")
def attachment_delete(
    attachment_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    attachment = db.execute(
        select(Attachment)
        .join(Task, Task.id == Attachment.task_id)
        .where(Attachment.id == attachment_id, Task.user_id == user.id)
    ).scalar_one_or_none()
    if attachment is None:
        return RedirectResponse("/tasks", status_code=303)

    task_id = attachment.task_id
    path = upload_root() / f"task_{task_id}" / attachment.stored_name
    path.unlink(missing_ok=True)
    db.delete(attachment)
    db.commit()
    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)


# ------------------------------------------------------- suivi du temps


def recompute_actual(task: Task | None = None) -> None:
    """Recalcule la duree reelle a partir des creneaux enregistres.

    Des qu'il existe au moins un creneau, il fait autorite : la saisie
    manuelle est ecrasee. Sinon deux sources de verite coexisteraient et on ne
    saurait plus laquelle croire.
    """
    if task is not None and task.time_entries:
        task.actual_minutes = task.tracked_minutes or None


def running_entry(db: Session, user: User) -> TimeEntry | None:
    return db.execute(
        select(TimeEntry)
        .options(joinedload(TimeEntry.task))
        .where(TimeEntry.user_id == user.id, TimeEntry.ended_at.is_(None))
        .order_by(TimeEntry.started_at.desc())
    ).scalars().first()


def stop_running(db: Session, user: User) -> TimeEntry | None:
    """Arrete le creneau en cours, s'il y en a un.

    Un seul chronometre a la fois : demarrer ailleurs arrete automatiquement
    le precedent. Laisser deux creneaux tourner en parallele produirait des
    durees cumulees superieures au temps reellement passe.
    """
    current = running_entry(db, user)
    if current is None:
        return None

    current.ended_at = datetime.now()
    recompute_actual(task=current.task)
    return current


def _start_timer(db: Session, user: User, request: Request, **cible) -> None:
    precedent = stop_running(db, user)
    db.add(TimeEntry(user_id=user.id, started_at=datetime.now(), **cible))
    db.commit()
    if precedent:
        flash(
            request,
            t('Chronometre precedent arrete ({0}) : {1}.', fmt_minutes(precedent.minutes), precedent.label),
            "info",
        )


@app.post("/tasks/{task_id}/timer/start")
def task_timer_start(
    task_id: int,
    request: Request,
    redirect_to: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    task = _owned_task(db, user, task_id)
    if task is None:
        return RedirectResponse("/tasks", status_code=303)
    # 3.8 : se mettre au travail fait passer la tache « en cours ».
    if task.status == STATUS_TODO:
        task.status = STATUS_DOING
    _start_timer(db, user, request, task_id=task_id)
    return RedirectResponse(safe_redirect(redirect_to, f"/tasks/{task_id}/edit"), status_code=303)


@app.post("/timer/stop")
def timer_stop(
    request: Request,
    redirect_to: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    entry = stop_running(db, user)
    if entry is None:
        return RedirectResponse(safe_redirect(redirect_to, "/"), status_code=303)

    cible = entry.target_url
    db.commit()
    flash(request, t('Creneau enregistre : {0}.', fmt_minutes(entry.minutes)))
    return RedirectResponse(safe_redirect(redirect_to, cible), status_code=303)


def parse_manual_entry(form) -> tuple[datetime | None, datetime | None, str]:
    """Lit une saisie manuelle « le tant, de telle heure a telle heure ».

    Renvoie (debut, fin, message d'erreur). Le message est vide si tout va
    bien. Un creneau qui se termine avant de commencer est traite comme
    passant minuit : de 22h00 a 01h00 dure trois heures, pas moins vingt et une.
    """
    jour = (form.get("day") or "").strip()
    debut_txt = (form.get("start") or "").strip()
    fin_txt = (form.get("end") or "").strip()

    if not (jour and debut_txt and fin_txt):
        return None, None, t("Indique la date, l'heure de debut et l'heure de fin.")

    try:
        jour_date = datetime.strptime(jour, "%Y-%m-%d").date()
    except ValueError:
        return None, None, t("Date invalide.")

    h1, m1 = parse_time_of_day(debut_txt, (-1, -1))
    h2, m2 = parse_time_of_day(fin_txt, (-1, -1))
    if h1 < 0 or h2 < 0:
        return None, None, t("Heure invalide.")

    debut = datetime.combine(jour_date, time(hour=h1, minute=m1))
    fin = datetime.combine(jour_date, time(hour=h2, minute=m2))
    if fin <= debut:
        fin += timedelta(days=1)   # creneau a cheval sur minuit

    if fin - debut > timedelta(hours=16):
        return None, None, t("Creneau de plus de 16 h : verifie les heures.")

    return debut, fin, ""


@app.post("/tasks/{task_id}/time-entries/new")
def task_entry_create(
    task_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    day: str = Form(""),
    start: str = Form(""),
    end: str = Form(""),
    note: str = Form(""),
):
    task = _owned_task(db, user, task_id)
    if task is None:
        return RedirectResponse("/tasks", status_code=303)

    debut, fin, erreur = parse_manual_entry(
        {"day": day, "start": start, "end": end}
    )
    if erreur:
        flash(request, erreur, "error")
        return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)

    task.time_entries.append(
        TimeEntry(
            user_id=user.id, started_at=debut, ended_at=fin, note=note.strip()[:200]
        )
    )
    db.flush()
    recompute_actual(task=task)
    db.commit()
    return RedirectResponse(f"/tasks/{task_id}/edit", status_code=303)


@app.post("/time-entries/{entry_id}/delete")
def entry_delete(
    entry_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    entry = db.execute(
        select(TimeEntry).where(
            TimeEntry.id == entry_id, TimeEntry.user_id == user.id
        )
    ).scalar_one_or_none()
    if entry is None:
        return RedirectResponse("/", status_code=303)

    cible = entry.target_url
    task = entry.task
    db.delete(entry)
    db.flush()
    # apres suppression, la duree reelle doit refleter les creneaux restants
    if task is not None:
        task.actual_minutes = task.tracked_minutes or None
    db.commit()
    return RedirectResponse(cible, status_code=303)


@app.get("/api/timer")
def api_timer(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Etat du chronometre, interroge par la barre du haut.

    La barre vit hors du <main> remplace par le rafraichissement automatique :
    elle se met a jour toute seule par cet appel, sans dependre de la page
    affichee.
    """
    entry = running_entry(db, user)
    if entry is None:
        return JSONResponse({"running": False})
    return JSONResponse(
        {
            "running": True,
            "label": entry.label,
            "started_at": entry.started_at.isoformat(),
            "url": entry.target_url,
        }
    )


# ---------------------------------------------------------------- flux ICS


@app.post("/settings/ics-token")
def regenerate_ics_token(
    request: Request,
    action: str = Form("create"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if action == "revoke":
        user.ics_token = None
        flash(request, t('Flux desactive. Les agendas abonnes ne recevront plus rien.'))
    else:
        user.ics_token = secrets.token_urlsafe(24)
        flash(request, t("Nouvelle adresse generee. L'ancienne ne fonctionne plus."))
    db.commit()
    return RedirectResponse("/settings", status_code=303)


@app.get("/feed/{token}.ics")
def ics_feed(token: str, db: Session = Depends(get_db)):
    """Flux public protege par le jeton. Aucune session requise.

    Un agenda ne sait pas s'authentifier : le secret est dans l'URL. C'est
    pourquoi le flux est en lecture seule et ne contient que des echeances.
    """
    user = db.execute(
        select(User).where(User.ics_token == token, User.ics_token.is_not(None))
    ).scalar_one_or_none()
    if user is None:
        return PlainTextResponse(t("Flux inconnu ou revoque."), status_code=404)

    # les 90 derniers jours suffisent : un agenda n'a pas besoin de tout
    # l'historique, et le flux reste leger a telecharger toutes les heures
    depuis = datetime.now() - timedelta(days=90)
    tasks = (
        db.execute(
            select(Task)
            .options(
                joinedload(Task.category),
                selectinload(Task.subtasks),
            )
            .where(
                Task.user_id == user.id,
                Task.deadline.is_not(None),
                Task.deadline >= depuis,
            )
            .order_by(Task.deadline)
        )
        .unique()
        .scalars()
        .all()
    )

    # Les activites partent en entier, avec leur regle de repetition : une
    # RRULE se replie toute seule cote agenda, inutile de la borner comme on
    # borne l'historique des taches.
    activites = (
        db.execute(
            select(Activity)
            .options(selectinload(Activity.skips))
            .where(Activity.user_id == user.id)
            .order_by(Activity.start_at)
        )
        .unique()
        .scalars()
        .all()
    )

    body = build_calendar(
        tasks,
        settings.base_url,
        f"Taskflow - {user.email}",
        activities=activites,
    )
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="taskflow.ics"'},
    )


# ---------------------------------------------------------------- API


# ------------------------------------------------------- replanification


def _plan_days(db: Session, user: User, start: date, horizon: int):
    """Charge les taches ouvertes et les repartit sur l'horizon."""
    tasks = (
        db.execute(
            select(Task)
            .options(joinedload(Task.category))
            .where(
                Task.user_id == user.id,
                Task.status != STATUS_DONE,
                Task.deadline.is_not(None),
                Task.deadline < datetime.combine(
                    start + timedelta(days=horizon), datetime.min.time()
                ),
            )
            .order_by(*ordre_taches())
        )
        .unique()
        .scalars()
        .all()
    )
    fin = start + timedelta(days=horizon - 1)
    activites = user_activities(db, user)
    return build_days(
        tasks,
        user,
        start,
        horizon,
        busy=busy_minutes(activites, start, fin),
        slots=slots_between(activites, start, fin),
    )


@app.get("/replan")
def replan(
    request: Request,
    horizon: int = Query(DEFAULT_HORIZON),
    minutes: str = Query(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    horizon = min(max(horizon, 7), 60)
    days = _plan_days(db, user, today, horizon)
    moves = suggest_moves(days, today)
    # Compteur anonyme : combien de decalages sont proposes (2.7).
    try:
        suivi.propositions_vues(db, user.id, moves)
    except Exception:
        log.exception("Compteur du Planning en echec")

    # Simulateur « je peux te livrer quand ? ». La duree peut venir d'une
    # saisie libre ou d'un palier de la liste habituelle.
    besoin = parse_int(minutes) or 0
    simulation = earliest_completion(days, besoin) if besoin else None

    return templates.TemplateResponse(
        request, "replan.html",
        {
            "user": user,
            "page": "replan",
            "live": True,
            # 3.6 : message d'un glisser-deposer ou d'un « Appliquer » -- la page
            # n'en affichait aucun, il ressortait plus tard sur une autre page.
            "flash": pop_flash(request),
            "today": date.today(),
            "days": days,
            "moves": moves,
            "totals": totals(days),
            "horizon": horizon,
            "simulation": simulation,
            "besoin": besoin,
            "durations": DURATION_CHOICES,
        },
    )


@app.post("/replan/apply")
def replan_apply(
    request: Request,
    task_id: str = Form(...),
    to_date: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Applique un decalage propose. Rien ne bouge sans passer par ici."""
    task = _owned_task(db, user, parse_int(task_id))
    if task is None or task.deadline is None:
        return RedirectResponse("/replan", status_code=303)

    try:
        cible = date.fromisoformat(to_date)
    except ValueError:
        return RedirectResponse("/replan", status_code=303)

    # On garde l'heure d'origine : seule la journee change. Une echeance
    # fixee a 17 h reste a 17 h, c'est l'heure a laquelle le travail doit
    # etre fini, pas une consequence du jour choisi.
    ancienne = task.deadline
    task.deadline = datetime.combine(cible, ancienne.time())
    # Changer l'echeance remet le cycle de rappels a zero, comme partout
    # ailleurs dans l'application.
    task.reminder_sent_at = None
    db.commit()
    suivi.incrementer(db, suivi.DECALAGES_APPLIQUES)

    flash(
        request,
        t('« {0} » decalee du {1:%d/%m} au {2:%d/%m}.', task.title, ancienne, cible),
    )
    return RedirectResponse("/replan", status_code=303)


@app.post("/replan/apply-all")
def replan_apply_all(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Applique d'un coup tous les decalages proposes.

    Rien n'est deplace sans cette validation explicite : un agenda qui se
    reorganise tout seul fait perdre la confiance qu'on a dans ses dates.
    """
    today = date.today()
    days = _plan_days(db, user, today, DEFAULT_HORIZON)
    moves = suggest_moves(days, today)

    for move in moves:
        task = move.task
        task.deadline = datetime.combine(move.to_date, task.deadline.time())
        task.reminder_sent_at = None
    db.commit()
    suivi.incrementer(db, suivi.DECALAGES_APPLIQUES, len(moves))

    if moves:
        flash(request, t('{0} tache(s) decalee(s).', len(moves)))
    else:
        flash(request, t('Aucun decalage a appliquer.'))
    return RedirectResponse("/replan", status_code=303)


@app.get("/search")
def search(
    request: Request,
    q: str = Query(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Recherche dans les taches : titre, notes et type.

    La recherche porte sur les taches terminees comme sur les taches en cours :
    retrouver ce qu'on a fait l'an dernier est le cas d'usage principal.
    """
    needle = q.strip()
    tasks: list[Task] = []

    # Deux caracteres au minimum : « a » ramenerait tout et ne rendrait
    # service a personne.
    if len(needle) >= 2:
        tasks = list(
            db.execute(
                select(Task)
                .options(joinedload(Task.category))
                .where(
                    Task.user_id == user.id,
                    or_(*search_filter(Task, [Task.title, Task.notes, Task.variant], needle)),
                )
                .order_by(Task.status == STATUS_DONE, Task.deadline.is_(None), Task.deadline)
                .limit(PAGE_SIZE)
            )
            .unique()
            .scalars()
        )
    return templates.TemplateResponse(
        request, "search.html",
        {
            "user": user,
            "page": "search",
            "q": needle,
            "tasks": tasks,
            "too_short": 0 < len(needle) < 2,
        },
    )


def _par_unite_libelle(valeur) -> str | None:
    """6 -> « 6min » ; 0,4 -> « 24 s » : sous la minute, la valeur par unite
    (un document, une personne) reste lisible au lieu de tomber a « 0min »."""
    if not valeur:
        return None
    if valeur < 1:
        return f"{round(valeur * 60)} s"
    return fmt_minutes(round(valeur))


@app.get("/api/estimate")
def api_estimate(
    category_id: int | None = Query(None),
    variant: str | None = Query(None),
    quantity: int = Query(1),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Appele par le formulaire a chaque changement de categorie/type/quantite."""
    result = suggest_minutes(db, user.id, category_id, variant, quantity)

    # on ramene la suggestion sur un palier existant, sinon la liste
    # deroulante ne pourrait pas la selectionner
    snapped = snap_minutes(result["minutes"])
    result["snapped"] = snapped
    result["label"] = fmt_minutes(snapped) if snapped else None
    result["per_unit_label"] = _par_unite_libelle(result["per_unit"])
    # 2.9 : calcul « base + par unite » -- la part fixe s'affiche aussi.
    result["base_label"] = (
        fmt_minutes(result["base"]) if result.get("model") == "base" else None
    )
    # L'ecart est annonce sur le total, pas sur l'unite : c'est le chiffre
    # qui sert a caler la journee. Non arrondi sur un palier, lui : « 8 h
    # plus ou moins 45 min » serait faux si on ramenait 45 a 30.
    result["spread_label"] = (
        fmt_minutes(result["spread_total"]) if result.get("spread_total") else None
    )
    libelle = CONFIDENCE_LABELS.get(result.get("confidence"))
    result["confidence_label"] = t(libelle) if libelle else None
    return JSONResponse(result)


# ---------------------------------------------------------------- activites


def activity_kind_choices(db: Session, user: User) -> list[str]:
    """Types proposes : les modeles de base, plus ceux deja saisis a la main.

    Meme principe que les options d'un champ de categorie : une valeur libre
    entree une fois est reproposee ensuite, sans passer par les reglages. La
    liste vit donc dans les donnees du compte et non dans une constante --
    « Kine » ou « Cours de guitare » n'ont aucune raison d'etre prevus a
    l'avance, et chacun a les siens sur une instance partagee.
    """
    utilises = (
        db.execute(
            select(Activity.kind)
            .where(Activity.user_id == user.id, Activity.kind != "")
            .distinct()
        )
        .scalars()
        .all()
    )
    connus = list(ACTIVITY_KINDS)
    minuscules = {k.lower() for k in connus}
    for kind in sorted(utilises, key=str.lower):
        if kind.lower() not in minuscules:
            connus.append(kind)
    return connus


def parse_activity_form(form) -> dict:
    """Lit le formulaire d'activite. Renvoie {} si la date est inexploitable.

    Une activite sans date n'a aucun sens : elle n'apparaitrait nulle part et
    ne bloquerait rien. On refuse plutot que de creer une ligne fantome.
    """
    start = parse_deadline(form.get("start_at"))
    if start is None:
        return {}

    duration = duration_from_form(form, "duration_minutes") or 60

    repeat = (form.get("repeat_kind") or "").strip()
    if repeat != ACTIVITY_REPEAT_WEEKLY:
        repeat = ACTIVITY_REPEAT_NONE

    coches = {c for c in form.getlist("repeat_weekdays") if c in "0123456"}
    mask = "".join("1" if str(i) in coches else "0" for i in range(7))

    until = None
    if repeat == ACTIVITY_REPEAT_WEEKLY:
        brut = (form.get("repeat_until") or "").strip()
        if brut:
            try:
                until = date.fromisoformat(brut)
            except ValueError:
                until = None
            # Une fin anterieure au debut viderait la serie sans rien dire :
            # on l'ignore et la serie reste ouverte.
            if until is not None and until < start.date():
                until = None

    kind = (form.get("kind") or "").strip()
    if kind == "__other__":
        kind = (form.get("kind_other") or "").strip()
    kind = kind[:40] or "Perso"

    return {
        "title": une_ligne(form.get("title"), 200),
        "kind": kind,
        "start_at": start,
        "duration_minutes": max(min(duration, 24 * 60), 5),
        "repeat_kind": repeat,
        "repeat_weekdays": mask if repeat == ACTIVITY_REPEAT_WEEKLY else "",
        "repeat_until": until,
        "notes": (form.get("notes") or "").strip(),
    }


@app.get("/activities")
def activity_list(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Liste des activites, avec les prochaines seances de chacune."""
    activites = user_activities(db, user)
    today = date.today()
    horizon = today + timedelta(days=60)

    lignes = []
    for activity in activites:
        prochaines = slots_for(activity, today, horizon)
        lignes.append(
            {
                "activity": activity,
                "next": prochaines[0] if prochaines else None,
                "count": len(prochaines),
            }
        )
    # Ce qui arrive bientot en premier ; les series terminees en bas.
    lignes.sort(key=lambda l: (l["next"] is None, l["next"].start_at if l["next"] else datetime.max))

    semaine = busy_minutes(activites, today, today + timedelta(days=6))
    return templates.TemplateResponse(
        request, "activities.html",
        {
            "user": user,
            "page": "activities",
            "live": True,
            "rows": lignes,
            "week_minutes": sum(semaine.values()),
            "flash": pop_flash(request),
        },
    )


@app.get("/activities/new")
def activity_new(
    request: Request,
    day: str = Query(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "activity_form.html",
        {
            "user": user,
            "page": "activities",
            "activity": None,
            "preset_day": day,
            "kinds": activity_kind_choices(db, user),
        },
    )


@app.post("/activities/new")
async def activity_create(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    form = await request.form()
    valeurs = parse_activity_form(form)
    if not valeurs or not valeurs["title"]:
        flash(request, t('Il faut au moins un intitule et une date de debut.'), "error")
        return RedirectResponse("/activities/new", status_code=303)

    activity = Activity(user_id=user.id, **valeurs)
    db.add(activity)
    db.commit()
    flash(request, t('Activite « {0} » ajoutee.', activity.title))
    return RedirectResponse("/activities", status_code=303)


@app.get("/activities/{activity_id}/edit")
def activity_edit(
    request: Request,
    activity_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    activity = _owned_activity(db, user, activity_id)
    if activity is None:
        return RedirectResponse("/activities", status_code=303)

    today = date.today()
    return templates.TemplateResponse(
        request, "activity_form.html",
        {
            "user": user,
            "page": "activities",
            "activity": activity,
            "preset_day": "",
            "kinds": activity_kind_choices(db, user),
            "next_slots": slots_for(activity, today, today + timedelta(days=60))[:8],
        },
    )


@app.post("/activities/{activity_id}/edit")
async def activity_update(
    request: Request,
    activity_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    activity = _owned_activity(db, user, activity_id)
    if activity is None:
        return RedirectResponse("/activities", status_code=303)

    form = await request.form()
    valeurs = parse_activity_form(form)
    if not valeurs or not valeurs["title"]:
        flash(request, t('Il faut au moins un intitule et une date de debut.'), "error")
        return RedirectResponse(f"/activities/{activity_id}/edit", status_code=303)

    for champ, valeur in valeurs.items():
        setattr(activity, champ, valeur)
    db.commit()
    flash(request, t('Activite enregistree.'))
    return RedirectResponse("/activities", status_code=303)


@app.post("/activities/{activity_id}/skip")
def activity_skip(
    request: Request,
    activity_id: int,
    day: str = Form(...),
    redirect_to: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Annule une seance sans casser la serie.

    La semaine ou il n'y a pas de volley, la journee doit retrouver sa
    capacite pleine sans qu'on ait a supprimer l'activite et a la recreer.
    """
    activity = _owned_activity(db, user, activity_id)
    if activity is None:
        return RedirectResponse("/activities", status_code=303)

    try:
        jour = date.fromisoformat(day)
    except (ValueError, TypeError):
        return RedirectResponse(safe_redirect(redirect_to, "/activities"), status_code=303)

    if jour not in activity.skipped_days:
        db.add(ActivitySkip(activity_id=activity.id, day=jour))
        db.commit()
        flash(request, t('Seance du {0:%d/%m} annulee.', jour))
    return RedirectResponse(safe_redirect(redirect_to, "/activities"), status_code=303)


@app.post("/activities/{activity_id}/unskip")
def activity_unskip(
    request: Request,
    activity_id: int,
    day: str = Form(...),
    redirect_to: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    activity = _owned_activity(db, user, activity_id)
    if activity is None:
        return RedirectResponse("/activities", status_code=303)

    try:
        jour = date.fromisoformat(day)
    except (ValueError, TypeError):
        return RedirectResponse(safe_redirect(redirect_to, "/activities"), status_code=303)

    for skip in list(activity.skips):
        if skip.day == jour:
            db.delete(skip)
    db.commit()
    return RedirectResponse(safe_redirect(redirect_to, f"/activities/{activity_id}/edit"), status_code=303)


@app.post("/activities/{activity_id}/delete")
def activity_delete(
    request: Request,
    activity_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    activity = _owned_activity(db, user, activity_id)
    if activity is None:
        return RedirectResponse("/activities", status_code=303)

    titre = activity.title
    db.delete(activity)
    db.commit()
    flash(request, t('Activite « {0} » supprimee. Les journees concernees retrouvent leur capacite pleine.', titre))
    return RedirectResponse("/activities", status_code=303)


# ------------------------------------------------------------ annonces


def admin_user(user: User = Depends(current_user)) -> User:
    """Dependance des pages d'administration.

    404 et non 403 pour tous les autres comptes : une page interdite
    confirme qu'elle existe, une page introuvable n'apprend rien.
    """
    if not announcements.is_admin(user):
        raise HTTPException(status_code=404)
    return user


# ------------------------------------------------- configuration des mails


def _acces_config_mails(request: Request, db: Session) -> tuple[str | None, User | None]:
    """(« premier » | « admin » | None, compte).

    Sans compte connecte : seulement tant qu'aucun compte n'existe (premier
    lancement). Ensuite : le seul compte administrateur.
    """
    user = None
    if request.session.get("user_id"):
        try:
            user = current_user(request, db)
        except (NotAuthenticated, EmailNotVerified):
            user = None
    if user is not None:
        return ("admin", user) if announcements.is_admin(user) else (None, user)
    if settings.mail_setup_page and candidatures._aucun_compte():
        return "premier", None
    return None, None


def _page_config_mails(request: Request, mode: str, user: User | None, *,
                       valeurs: dict | None = None, error: str = "",
                       info: str = "", status: int = 200):
    return templates.TemplateResponse(
        request, "mail_setup.html",
        {"mode": mode, "user": user, "page": "settings",
         "v": valeurs or mailsetup.valeurs_formulaire(),
         "depuis_interface": mailsetup.depuis_interface(),
         "error": error, "info": info, "flash": pop_flash(request)},
        status_code=status,
    )


@app.get("/configuration/mails")
def config_mails_form(request: Request, db: Session = Depends(get_db)):
    mode, user = _acces_config_mails(request, db)
    if mode is None:
        if user is not None:
            raise HTTPException(status_code=404)
        return redirect_to_login()
    return _page_config_mails(request, mode, user)


@app.post("/configuration/mails")
async def config_mails_submit(request: Request, db: Session = Depends(get_db)):
    mode, user = _acces_config_mails(request, db)
    if mode is None:
        if user is not None:
            raise HTTPException(status_code=404)
        return redirect_to_login()
    form = await request.form()
    action = form.get("action") or "save"

    # Changer le serveur d'envoi detourne tous les mails, liens de
    # reinitialisation compris : une session volee ne doit pas y suffire.
    if mode == "admin" and not verify_password(form.get("admin_password") or "", user.password_hash):
        valeurs, _err = mailsetup.lire_formulaire(form)
        valeurs["securite"] = form.get("securite") or "starttls"
        valeurs["mot_de_passe_connu"] = bool(settings.smtp_password)
        return _page_config_mails(request, mode, user, valeurs=valeurs, status=403,
                                  error=t("Mot de passe du compte incorrect : rien n'a ete modifie."))

    if action == "skip" and mode == "premier":
        mailsetup.passer()
        return RedirectResponse("/register", status_code=303)
    if action == "reset" and mode == "admin":
        mailsetup.revenir_au_env()
        flash(request, t("Reglages mail : retour aux valeurs du fichier .env."))
        return RedirectResponse("/configuration/mails", status_code=303)

    valeurs, erreur = mailsetup.lire_formulaire(form)
    if erreur:
        affichage = {**valeurs, "securite": form.get("securite") or "starttls",
                     "mot_de_passe_connu": bool(valeurs["smtp_password"])}
        return _page_config_mails(request, mode, user, valeurs=affichage,
                                  error=t(erreur), status=400)

    mailsetup.enregistrer(valeurs)
    log.info("Reglages mail enregistres depuis l'interface (%s)", mode)

    if action == "test":
        destinataire = valeurs["admin_email"] or (user.email if user else "")
        if not destinataire:
            return _page_config_mails(request, mode, user, error=t(
                "Reglages enregistres, mais aucune adresse a qui envoyer le test : "
                "renseigne l'adresse de l'administrateur."))
        cle = str(user.id) if user else f"setup:{ratelimit.ip_key(request) or 'anon'}"
        attente = ratelimit.bloque("test_mail", cle)
        if attente:
            return _page_config_mails(request, mode, user, error=ratelimit.message(attente))
        ratelimit.compter("test_mail", cle)
        succes, detail = send_email(
            destinataire, t("Taskflow : test d'envoi"),
            t("Si tu lis ce message, les mails de Taskflow partent correctement."),
        )
        if succes:
            return _page_config_mails(request, mode, user, info=t(
                "Reglages enregistres. Mail de test envoye a {0} : pense a regarder les indesirables.",
                destinataire))
        # Ici le detail technique s'affiche : c'est l'operateur qui regle
        # son propre serveur, il a besoin de la cause exacte.
        log.warning("Mail de test (configuration) non envoye : %s", detail)
        return _page_config_mails(request, mode, user, error=t(
            "Reglages enregistres, mais l'envoi a echoue : {0}", detail))

    if mode == "premier":
        return RedirectResponse("/register", status_code=303)
    flash(request, t("Reglages mail enregistres."))
    return RedirectResponse("/configuration/mails", status_code=303)


# ------------------------------------------------------ candidatures


def etat_instance(db: Session) -> dict:
    """Totaux pour l'administrateur : aucun detail sur un compte en
    particulier (voir la page confidentialite)."""
    comptes = db.execute(select(func.count()).select_from(User)).scalar_one()
    confirmes = db.execute(
        select(func.count()).select_from(User).where(User.email_verified_at.is_not(None))
    ).scalar_one()
    stockage = db.execute(select(func.coalesce(func.sum(Attachment.size_bytes), 0))).scalar_one()
    try:
        disque = shutil.disk_usage(upload_root())
        libre_mb, total_mb = disque.free // (1024 * 1024), disque.total // (1024 * 1024)
    except OSError:
        libre_mb = total_mb = None
    return {
        "accounts": comptes,
        "verified": confirmes,
        "storage_mb": round(int(stockage) / (1024 * 1024), 1),
        "storage_cap_mb": settings.storage_total_mb,
        "disk_free_mb": libre_mb,
        "disk_total_mb": total_mb,
        "min_free_mb": settings.min_free_disk_mb,
        "mode": candidatures.mode(),
    }


@app.get("/admin/candidatures")
def admin_candidatures(
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    return templates.TemplateResponse(
        request, "admin_candidatures.html",
        {
            "user": user,
            "page": "admin",
            "pending": candidatures.en_attente(db),
            "invites": candidatures.invitations(db),
            "refused": candidatures.refusees(db),
            "instance": etat_instance(db),
            "activites": dict(candidatures.ACTIVITES),
            "outils": dict(candidatures.OUTILS),
            "sources": dict(candidatures.SOURCES),
            "expire_le": candidatures.expire_le,
            "expiree": candidatures.invitation_expiree,
            "keep_days": settings.candidature_keep_days,
            "flash": pop_flash(request),
            # 2.7 : de quoi juger la phase de test, en totaux seulement.
            "precision": suivi.precision_par_mois(db),
            "compteurs": suivi.compteurs_par_mois(db),
            "suspendus": db.execute(select(User).where(User.suspended_at.is_not(None))
                                    .order_by(User.suspended_at.desc())).scalars().all(),
            "maintenant": datetime.now(),
        },
    )


@app.post("/admin/candidatures/{demande_id}/note")
def admin_candidature_note(
    demande_id: int,
    request: Request,
    note: str = Form(""),
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Note privee sur une demande (« vu au salon », « client de X ») :
    visible de l'administrateur seul, effacee avec la demande."""
    demande = db.get(AccessRequest, demande_id)
    if demande is not None:
        demande.admin_note = "".join(c for c in note.replace("\r\n", "\n")
                                     if c == "\n" or c.isprintable()).strip()[:1000]
        db.commit()
        flash(request, t("Note enregistree."))
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/comptes/suspendre")
def admin_account_suspend(
    request: Request,
    email: str = Form(""),
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Suspend un compte, par son adresse : plus de connexion ni de mails,
    toutes les sessions tombent, les donnees restent. Reversible.

    L'adresse est saisie a la main plutot que choisie dans une liste : la
    page d'administration ne montre pas la liste des comptes (page
    confidentialite)."""
    email = une_ligne(email, 255).strip().lower()
    cible = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if cible is None:
        flash(request, t("Aucun compte avec cette adresse."), "error")
    elif cible.id == user.id:
        flash(request, t("Tu ne peux pas suspendre ton propre compte."), "error")
    elif cible.suspended_at is not None:
        flash(request, t("Ce compte est deja suspendu."), "error")
    else:
        cible.suspended_at = datetime.now()
        end_all_sessions(None, cible)
        db.commit()
        log.info("Compte suspendu par l'administrateur (n° %s)", cible.id)
        flash(request, t("Compte {0} suspendu : plus de connexion ni de mails, donnees conservees.", cible.email))
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/comptes/{compte_id}/reactiver")
def admin_account_reactivate(
    compte_id: int,
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    cible = db.get(User, compte_id)
    if cible is not None and cible.suspended_at is not None:
        cible.suspended_at = None
        # Le compte repart comme s'il venait de se connecter : sinon la purge
        # des comptes dormants pourrait le viser des le lendemain.
        cible.last_login_at = datetime.now()
        cible.inactivity_warned_at = None
        db.commit()
        log.info("Compte reactive par l'administrateur (n° %s)", cible.id)
        flash(request, t("Compte {0} reactive.", cible.email))
    return RedirectResponse("/admin/candidatures", status_code=303)


def _demande(db: Session, demande_id: int, *etats) -> AccessRequest | None:
    demande = db.get(AccessRequest, demande_id)
    return demande if demande is not None and demande.status in etats else None


def _envoyer_invitation(request: Request, background: BackgroundTasks, demande: AccessRequest) -> None:
    sujet, corps = candidatures.mail_invitation(demande)
    background.add_task(send_access_mail, demande.email, sujet, corps)
    flash(request, t("Invitation envoyee a {0} (valable {1} jours).", demande.email, settings.invitation_days))


def _limite_admin(request: Request, user: User) -> bool:
    attente = ratelimit.bloque("admin_invite", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return True
    ratelimit.compter("admin_invite", str(user.id))
    return False


@app.post("/admin/candidatures/{demande_id}/accepter")
def admin_candidature_accept(
    demande_id: int,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    demande = _demande(db, demande_id, DEMANDE_EN_ATTENTE)
    if demande is None:
        flash(request, t("Cette demande a deja ete traitee."), "error")
    elif not _limite_admin(request, user):
        candidatures.accepter(db, demande)
        _envoyer_invitation(request, background, demande)
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/candidatures/{demande_id}/refuser")
def admin_candidature_refuse(
    demande_id: int,
    request: Request,
    background: BackgroundTasks,
    notify: str = Form(""),
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    demande = _demande(db, demande_id, DEMANDE_EN_ATTENTE)
    if demande is None:
        flash(request, t("Cette demande a deja ete traitee."), "error")
        return RedirectResponse("/admin/candidatures", status_code=303)
    candidatures.refuser(db, demande)
    if notify:
        sujet, corps = candidatures.mail_refus(demande)
        background.add_task(send_access_mail, demande.email, sujet, corps)
        flash(request, t("Demande refusee, {0} est prevenu(e) par mail.", demande.email))
    else:
        flash(request, t("Demande refusee, sans mail."))
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/invitations/nouvelle")
def admin_invitation_new(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(""),
    name: str = Form(""),
    lang: str = Form("fr"),
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    email = une_ligne(email, 255).strip().lower()
    if not email_valide(email):
        flash(request, t("Cette adresse ne semble pas valide."), "error")
        return RedirectResponse("/admin/candidatures", status_code=303)
    if _limite_admin(request, user):
        return RedirectResponse("/admin/candidatures", status_code=303)
    demande = candidatures.inviter(db, email, une_ligne(name, 80), lang)
    if demande is None:
        flash(request, t("Cette adresse a deja un compte."), "error")
    else:
        _envoyer_invitation(request, background, demande)
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/invitations/{demande_id}/renvoyer")
def admin_invitation_resend(
    demande_id: int,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    demande = _demande(db, demande_id, DEMANDE_ACCEPTEE)
    if demande is not None and not _limite_admin(request, user):
        candidatures.accepter(db, demande)
        _envoyer_invitation(request, background, demande)
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/invitations/{demande_id}/annuler")
def admin_invitation_cancel(
    demande_id: int,
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    demande = _demande(db, demande_id, DEMANDE_ACCEPTEE, DEMANDE_REFUSEE)
    if demande is not None:
        db.delete(demande)
        db.commit()
        flash(request, t("Supprime : le lien envoye ne fonctionne plus."))
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.get("/admin/annonces")
def admin_announcements(
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    a_traiter = announcements.versions_a_traiter(db)
    historique = db.execute(
        select(Announcement).order_by(Announcement.id.desc()).limit(30)
    ).scalars().all()
    return templates.TemplateResponse(
        request, "admin_announcements.html",
        {
            "user": user,
            "page": "admin",
            "pending": a_traiter,
            # L'annonce couvre toutes les versions en attente : c'est la
            # plus recente qui fait foi pour la suite.
            "cover_version": a_traiter[0]["version"] if a_traiter else None,
            "history": historique,
            "stats": announcements.statistiques(db),
            "default_title": announcements.TITRE_DEFAUT,
            "flash": pop_flash(request),
            # 2.8 : message a tous
            "nb_destinataires": len(announcements.destinataires(db)),
            "prochain_mail": announcements.prochain_mail_possible(db),
            "modele": MESSAGE_MODELE,
        },
    )


# Texte propose par defaut dans « Ecrire un message » : l'appel aux retours,
# le message le plus courant. Modifiable avant l'envoi.
MESSAGE_MODELE = {
    "title": "Ton avis nous intéresse",
    "body": "Salut ! Taskflow s’améliore grâce à vos retours. Une idée, un bug, "
            "quelque chose qui t’agace ou qui te manque ? Dis-le-nous en deux minutes, on lit tout.",
    "title_en": "We'd love your feedback",
    "body_en": "Hi! Taskflow gets better thanks to your feedback. An idea, a bug, something "
               "that annoys you or that's missing? Tell us in two minutes, we read everything.",
}


@app.post("/admin/messages")
async def admin_message_send(
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Message libre a tous les comptes : bandeau et/ou mail, dans la langue
    de chacun. Le mail est limite a un tous les BROADCAST_MAIL_MIN_DAYS jours
    (page confidentialite : des messages rares)."""
    form = await request.form()
    titre = str(form.get("title", "")).strip()
    corps = str(form.get("body", ""))
    bandeau, mail = bool(form.get("banner")), bool(form.get("mail"))
    if not titre or not announcements.paragraphes(corps):
        flash(request, t("Donne un titre et un message."), "error")
        return RedirectResponse("/admin/annonces#message", status_code=303)
    if not bandeau and not mail:
        flash(request, t("Coche au moins le bandeau ou le mail."), "error")
        return RedirectResponse("/admin/annonces#message", status_code=303)
    if mail and (prochain := announcements.prochain_mail_possible(db)) is not None:
        flash(request, t("Un seul message par mail par mois : le prochain pourra partir le {0}.",
                         fmt_date(prochain)), "error")
        return RedirectResponse("/admin/annonces#message", status_code=303)
    annonce = announcements.publier_message(
        db, titre, corps, str(form.get("title_en", "")), str(form.get("body_en", "")),
        bandeau=bandeau, mail=mail, bouton_retour=bool(form.get("feedback")))
    if mail:
        background.add_task(announcements.envoyer_message, annonce.id)
    log.info("Message a tous n° %s publie (bandeau=%s, mail=%s)", annonce.id, bandeau, mail)
    nb = len(announcements.destinataires(db))
    if mail and bandeau:
        flash(request, t("Message publie en bandeau, et en cours d'envoi par mail a {0} compte(s).", nb))
    elif mail:
        flash(request, t("Message en cours d'envoi par mail a {0} compte(s).", nb))
    else:
        flash(request, t("Message publie en bandeau : chaque compte le verra a sa prochaine visite."))
    return RedirectResponse("/admin/annonces", status_code=303)


@app.post("/admin/bilan")
def admin_report_now(
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Bilan du mois en cours, tout de suite, a l'adresse ADMIN_EMAIL."""
    if suivi.envoyer_bilan(db, en_cours=True):
        flash(request, t("Bilan du mois en cours envoye a {0}.", settings.admin_email))
    else:
        flash(request, t("Le bilan n'a pas pu partir : verifie la configuration des mails."), "error")
    return RedirectResponse("/admin/candidatures", status_code=303)


@app.post("/admin/annonces/publier")
async def admin_announcement_publish(
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Publie les points coches, dans l'ordre de la page.

    Chaque point du journal arrive en deux champs : la case (item_on_N) et
    le texte reformulable (item_text_N). Un texte modifie mais non coche
    n'est pas publie : c'est la case qui decide, pas la saisie.
    """
    form = await request.form()
    version = str(form.get("version", "")).strip()
    a_traiter = {v["version"] for v in announcements.versions_a_traiter(db)}
    if version not in a_traiter:
        flash(request, t("Cette version a deja ete traitee, ou n'existe pas dans le journal."), "error")
        return RedirectResponse("/admin/annonces", status_code=303)

    indices = sorted(
        int(k.removeprefix("item_on_")) for k in form.keys()
        if k.startswith("item_on_") and k.removeprefix("item_on_").isdigit()
    )
    points = [str(form.get(f"item_text_{i}", "")) for i in indices]
    points += str(form.get("extra", "")).splitlines()
    points = announcements.nettoyer(points)
    if not points:
        flash(request, t('Rien a publier : coche au moins un point, ou ecris-en un.'), "error")
        return RedirectResponse("/admin/annonces", status_code=303)

    annonce = announcements.publier(db, version, str(form.get("title", "")), points)
    log.info("Annonce %s publiee (%s point(s), version %s)", annonce.id, len(points), version)
    flash(request, t('Annonce publiee : {0} point(s). Chaque compte la verra a sa prochaine visite, toi compris.', len(points)))
    return RedirectResponse("/admin/annonces", status_code=303)


@app.post("/admin/annonces/ignorer")
def admin_announcement_skip(
    request: Request,
    version: str = Form(""),
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    """Pour une mise a jour sans rien de visible : les versions en attente
    sont marquees traitees, personne ne voit rien."""
    version = version.strip()
    if version not in {v["version"] for v in announcements.versions_a_traiter(db)}:
        flash(request, t("Cette version a deja ete traitee, ou n'existe pas dans le journal."), "error")
        return RedirectResponse("/admin/annonces", status_code=303)
    announcements.ignorer(db, version)
    flash(request, t('Versions marquees comme traitees, sans annonce.'))
    return RedirectResponse("/admin/annonces", status_code=303)


@app.post("/admin/annonces/{announcement_id}/retirer")
def admin_announcement_retire(
    announcement_id: int,
    request: Request,
    user: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    annonce = db.get(Announcement, announcement_id)
    if annonce is not None and annonce.status == ANNONCE_PUBLIEE:
        announcements.retirer(db, annonce)
        flash(request, t("Annonce retiree : ceux qui ne l'ont pas encore vue ne la verront pas."))
    return RedirectResponse("/admin/annonces", status_code=303)


# ------------------------------------------------------ mise a jour


# ------------------------------------------------------ designer (3.1)
# Banc d'essai visuel du compte administrateur : cinq habillages appliques
# aux pages existantes. Le choix reste dans la session (voir app/designs.py).


@app.get("/admin/designer")
def admin_designer(
    request: Request,
    user: User = Depends(admin_user),
):
    return templates.TemplateResponse(
        request, "admin_designer.html",
        {
            "user": user,
            "page": "designer",
            "designs": designs.liste(),
            "actif": designs.pour(request, user),
            "flash": pop_flash(request),
        },
    )


@app.post("/admin/designer")
def admin_designer_choose(
    request: Request,
    design: str = Form(""),
    user: User = Depends(admin_user),
):
    choix = designs.valide(design)
    if choix:
        request.session[designs.CLE_SESSION] = choix
        flash(request, t("Habillage applique : {0}.", designs.DESIGNS[choix][0]))
    else:
        # Valeur vide ou inconnue : retour a l'interface d'origine.
        request.session.pop(designs.CLE_SESSION, None)
        flash(request, t("Interface d'origine retablie."))
    return RedirectResponse("/admin/designer", status_code=303)


# ------------------------------------------------------ assistant IA (3.4)
# Essai reserve a l'administrateur : un modele local (Ollama) repond aux
# questions d'utilisation a partir du guide. Ni lecture ni ecriture en base,
# questions jamais enregistrees (voir app/assistant.py).


@app.post("/admin/assistant")
async def admin_assistant(
    request: Request,
    user: User = Depends(admin_user),
):
    if not assistant.actif():
        raise HTTPException(status_code=404)
    cle = f"u{user.id}"
    attente = ratelimit.bloque("assistant", cle)
    if attente:
        return JSONResponse({"error": ratelimit.message(attente)}, status_code=429)
    try:
        corps = await request.json()
    except Exception:
        corps = None
    if not isinstance(corps, dict):
        return JSONResponse({"error": t("Requete invalide.")}, status_code=400)
    ratelimit.compter("assistant", cle)
    question = corps.get("question")
    if not isinstance(question, str):
        question = ""
    langue_page = i18n.langue()
    try:
        # L'appel a Ollama bloque plusieurs secondes : hors de la boucle
        # principale, pour que les autres pages restent servies pendant ce
        # temps. La langue est reposee dans le fil de calcul.
        def _repondre():
            with i18n.en_langue(langue_page):
                return assistant.demander(question, corps.get("history"), langue_page)
        reponse = await run_in_threadpool(_repondre)
    except assistant.AssistantError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    return JSONResponse({"answer": reponse}, headers={"Cache-Control": "no-store"})


@app.get("/admin/mise-a-jour")
def admin_update_page(
    request: Request,
    user: User = Depends(admin_user),
):
    return templates.TemplateResponse(
        request, "admin_update.html",
        {
            "user": user,
            "page": "admin",
            "archives": updater.archives(),
            "github": updater.release_github(),
            "etat": updater.etat_pour_affichage(),
            "service_ok": updater.service_installe(),
            "journal": updater.journal(),
            "updates_dir": str(Path(settings.updates_dir).resolve()),
            # Heure de la demande en cours, pour que le suivi ne confonde
            # pas le resultat d'une mise a jour precedente avec celle-ci.
            "requested_at": request.session.get("update_requested_at", ""),
            "requested": request.session.get("update_requested", ""),
            "flash": pop_flash(request),
        },
    )


@app.post("/admin/mise-a-jour/verifier")
def admin_update_check(request: Request, user: User = Depends(admin_user)):
    """« Verifier maintenant » : le seul appel a GitHub qui fait attendre."""
    rel = updater.verifier_github()
    if rel:
        flash(request, t("Derniere release sur GitHub : {0}.", rel["version"]))
    else:
        flash(request, t("GitHub n'a pas pu etre interroge : {0}", updater.release_github()["erreur"]), "error")
    return RedirectResponse("/admin/mise-a-jour", status_code=303)


@app.post("/admin/mise-a-jour")
def admin_update_request(
    request: Request,
    archive: str = Form(""),
    github: str = Form(""),
    user: User = Depends(admin_user),
):
    if github:
        # Seule la derniere release connue peut etre demandee : la page ne
        # doit pas servir a installer une version arbitraire.
        rel = updater.release_github()["release"]
        if not rel or rel["version"] != github or not rel["asset_ok"]:
            flash(request, t("Cette release n'est plus la derniere disponible : verifie a nouveau."), "error")
            return RedirectResponse("/admin/mise-a-jour", status_code=303)
        archive = f"github:v{github}"
    else:
        disponibles = {a["name"] for a in updater.archives()}
        if archive not in disponibles:
            flash(request, t("Cette archive n'est plus dans le dossier des mises a jour."), "error")
            return RedirectResponse("/admin/mise-a-jour", status_code=303)
    if not updater.service_installe():
        flash(request, t("Le service de mise a jour n'est pas installe : lance une fois install.sh a la main depuis le serveur."), "error")
        return RedirectResponse("/admin/mise-a-jour", status_code=303)
    if updater.en_attente() or (updater.statut() or {}).get("state") == "en_cours":
        flash(request, t('Une mise a jour est deja en cours.'), "error")
        return RedirectResponse("/admin/mise-a-jour", status_code=303)

    if github:
        updater.demander_github(github)
    else:
        updater.demander(archive)
    request.session["update_requested_at"] = datetime.now().isoformat(timespec="seconds")
    request.session["update_requested"] = archive
    log.info("Mise a jour demandee depuis l'interface : %s", archive)
    return RedirectResponse("/admin/mise-a-jour", status_code=303)


@app.get("/admin/mise-a-jour/statut")
def admin_update_status(user: User = Depends(admin_user)):
    """Suivi pour la page ouverte : interroge toutes les 3 secondes."""
    etat = updater.etat_pour_affichage()
    etat["log"] = updater.journal(25)
    return JSONResponse(etat, headers={"Cache-Control": "no-store"})


@app.post("/annonces/vue")
def announcement_seen(
    request: Request,
    upto: int = Form(0),
    next: str = Form("/"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """« Compris » sur le bandeau : il ne reviendra plus, sur aucun appareil
    -- le suivi est sur le compte, pas dans le navigateur."""
    announcements.marquer_lues(db, user, upto or None)
    return RedirectResponse(safe_redirect(next, "/"), status_code=303)


@app.get("/sw.js")
def service_worker():
    """Le service worker, servi a la racine.

    Un service worker ne controle que les pages situees sous son adresse :
    depuis /static/sw.js, il ne verrait que /static/. D'ou cette route, qui
    sert le fichier depuis /. Cache-Control: no-cache pour que le navigateur
    reverifie a chaque visite et prenne une nouvelle version sans attendre.
    """
    return FileResponse(
        "app/static/sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/confidentialite")
def privacy_page(request: Request):
    """Mentions legales et traitement des donnees, consultable sans compte.

    Publique a dessein : quelqu'un a qui on envoie un lien doit pouvoir lire
    ce qu'il advient de ses donnees AVANT de creer un compte. Une politique
    derriere une connexion ne sert a rien.
    """
    return templates.TemplateResponse(
        request, "privacy.html",
        {
            "operateur": settings.legal_operator.strip(),
            "lieu": settings.legal_location.strip(),
            "cdn": settings.legal_cdn.strip(),
            "autorite": _autorite_controle(),
            "chiffre": settings.backup_encrypted,
            "non_lucratif": settings.legal_nonprofit,
            "contact": (settings.legal_contact or settings.admin_email).strip(),
            "retention": settings.backup_retention_days,
            "jours_invitation_projet": projets.INVITATION_JOURS,
            "smtp_nom": settings.smtp_provider or t("le fournisseur de messagerie"),
            "backup_nom": settings.backup_provider or t("un stockage distant"),
            "inactif_avertissement": settings.inactive_warn_days,
            "inactif_suppression": settings.inactive_delete_days,
            "non_confirme_jours": (
                settings.unverified_delete_days
                if settings.require_email_verification else 0
            ),
            "candidature_heures": settings.candidature_confirm_hours,
            "candidature_jours": settings.candidature_keep_days,
            "base_url": settings.base_url.rstrip("/"),
        },
    )


def _autorite_controle() -> dict | None:
    """LEGAL_AUTHORITY=« Nom|https://site » -> {nom, site}, sinon None.

    Le site n'est retenu qu'en https : un lien mal saisi ne doit pas envoyer
    les visiteurs n'importe ou depuis une page qui parle de leurs droits.
    """
    brut = (settings.legal_authority or "").strip()
    if not brut:
        return None
    nom, _, site = brut.partition("|")
    nom, site = nom.strip(), site.strip()
    if not nom:
        return None
    return {"nom": nom, "site": site if site.startswith("https://") else ""}


@app.get("/healthz")
def healthz():
    """Sonde de bon fonctionnement (install.sh, Uptime Kuma...).

    Avant la 2.6, elle repondait « ok » sans rien verifier : une application
    qui ne pouvait plus ouvrir sa base passait le controle. Elle lit
    maintenant la vraie base et verifie que le planificateur (rappels,
    recap, purges) tourne. 503 si l'un des deux manque. Rien de sensible
    dans la reponse : elle est publique.
    """
    from .db import SessionLocal
    from .scheduler import scheduler

    etat = {"database": False, "scheduler": bool(scheduler.running)}
    try:
        with SessionLocal() as db:
            db.execute(select(func.count()).select_from(User)).scalar_one()
        etat["database"] = True
    except Exception:
        log.exception("healthz : base inaccessible")
    ok = all(etat.values())
    return JSONResponse({"status": "ok" if ok else "degraded", **etat},
                        status_code=200 if ok else 503)



# ===========================================================================
# 3.0 : projets partages. Toutes les regles sont dans projets.py ; chaque
# route commence par verifier l'adhesion (projets.adhesion), seul controle
# d'acces, et ne fait confiance a aucun identifiant venu du formulaire sans
# le rapporter a CE projet.
# ===========================================================================

def _projet_ou_404(db: Session, projet_id: int, user: User):
    from .models import Project
    moi = projets.adhesion(db, projet_id, user)
    if moi is None:
        # Meme reponse qu'un projet inexistant : on ne revele pas qu'il existe.
        raise HTTPException(status_code=404)
    return db.get(Project, projet_id), moi


def _membre_du_projet(projet, membre_id) -> "ProjectMember | None":
    from .models import PROJET_ACTIF
    for m in projet.members:
        if m.id == membre_id and m.status == PROJET_ACTIF:
            return m
    return None


def _tache_du_projet(db: Session, projet, tache_id: int) -> Task | None:
    tache = db.get(Task, tache_id)
    return tache if tache is not None and tache.project_id == projet.id else None


def _retour_projet(projet_id: int) -> RedirectResponse:
    return RedirectResponse(f"/projets/{projet_id}", status_code=303)


@app.get("/guides/{cle}")
def guide_modele(
    cle: str,
    request: Request,
    retour: str = "",
    user: User = Depends(current_user),
):
    """3.5 : guide d'utilisation d'un modele de projet (video + etapes).
    Seuls les modeles qui declarent un guide en ont un ; les autres : 404."""
    m = modeles_projet.MODELES.get(cle)
    if m is None or not m.get("guide"):
        raise HTTPException(status_code=404)
    # Retour vers une page de projet seulement : jamais une adresse externe.
    if not re.fullmatch(r"/projets(/\d+(/budget)?)?", retour or ""):
        retour = "/projets"
    return templates.TemplateResponse(
        request, "guide.html",
        {"user": user, "page": "projets", "modele": m, "retour": retour,
         "video": modeles_projet.fichier_guide(m, i18n.langue())},
    )


@app.get("/projets")
def projets_liste(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return templates.TemplateResponse(
        request, "projets.html",
        {
            "user": user,
            "page": "projets",
            "flash": pop_flash(request),
            "mes_projets": projets.mes_projets(db, user),
            "invitations": projets.invitations_pour(db, user),
            "nom_defaut": projets.nom_par_defaut(user),
            "jours_invitation": projets.INVITATION_JOURS,
        },
    )


@app.post("/projets/nouveau")
def projet_nouveau(
    request: Request,
    name: str = Form(""),
    display_name: str = Form(""),
    modele: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not une_ligne(name, 120).strip():
        flash(request, t("Donne un nom au projet."), "error")
        return RedirectResponse("/projets", status_code=303)
    projet = projets.creer(db, user, name, display_name, modele)
    if projet is None:
        flash(request, t("Tu as atteint le nombre maximum de projets ({0}).", projets.MAX_PROJETS), "error")
        return RedirectResponse("/projets", status_code=303)
    flash(request, t("Projet cree. Invite maintenant les personnes qui y participent."))
    return _retour_projet(projet.id)


@app.post("/projets/invitations/{inv_id}/accepter")
def projet_invitation_accepter(
    inv_id: int,
    request: Request,
    display_name: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    inv = projets.invitation_pour(db, inv_id, user)
    if inv is None:
        flash(request, t("Cette invitation n'est plus valable."), "error")
        return RedirectResponse("/projets", status_code=303)
    projets.accepter(db, inv, user, display_name)
    flash(request, t("Bienvenue dans le projet « {0} ».", inv.project.name))
    return _retour_projet(inv.project_id)


@app.post("/projets/invitations/{inv_id}/refuser")
def projet_invitation_refuser(
    inv_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    inv = projets.invitation_pour(db, inv_id, user)
    if inv is not None:
        projets.refuser(db, inv)
        flash(request, t("Invitation refusee."))
    return RedirectResponse("/projets", status_code=303)


@app.get("/projets/{projet_id}")
def projet_page(
    projet_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    return templates.TemplateResponse(
        request, "projet.html",
        {
            "user": user,
            "page": "projets",
            "flash": pop_flash(request),
            "projet": projet,
            "moi": moi,
            "proprio": moi.role == PROJET_PROPRIETAIRE,
            "vue": projets.vue(db, projet, moi),
            "expiree": projets.invitation_expiree,
            "max_membres": projets.MAX_MEMBRES,
        },
    )


@app.post("/projets/{projet_id}/taches")
def projet_tache_nouvelle(
    projet_id: int,
    request: Request,
    background: BackgroundTasks,
    title: str = Form(""),
    member_id: int = Form(0),
    deadline: str = Form(""),
    estimated_minutes: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _projet_ou_404(db, projet_id, user)
    pour = _membre_du_projet(projet, member_id) or moi
    if not une_ligne(title, 200).strip():
        flash(request, t("Donne un intitule a la tache."), "error")
        return _retour_projet(projet_id)
    minutes = parse_int(estimated_minutes)
    # Le formulaire du projet ne demande qu'une date : 18 h, comme une tache
    # creee depuis le calendrier, plutot que minuit -- sinon elle serait en
    # retard des le matin du jour dit.
    echeance = parse_deadline(deadline)
    if echeance is not None and len(deadline.strip()) == 10:
        echeance = echeance.replace(hour=18, minute=0)
    tache = projets.ajouter_tache(
        db, projet, pour, title, echeance,
        minutes if minutes and 0 < minutes <= 100000 else None)
    _prevenir_attribution(request, background, db, projet, tache, moi, pour)
    flash(request, t("Tache ajoutee pour {0}.", pour.display_name))
    return _retour_projet(projet_id)


def _prevenir_attribution(request, background, db, projet, tache, moi, pour) -> None:
    """Mail a la personne a qui on confie une tache -- pas a soi-meme, et
    pas au-dela d'un certain rythme : chaque mail passe par le serveur
    d'envoi de l'operateur."""
    if pour.user_id == moi.user_id or pour.user is None:
        return
    destinataire = pour.user
    if destinataire.suspended_at is not None or destinataire.email_verified_at is None:
        return
    if ratelimit.bloque("projet_mail", str(moi.user_id)):
        return
    ratelimit.compter("projet_mail", str(moi.user_id))
    sujet, corps = projets.mail_attribution(projet, tache, moi.display_name, destinataire)
    background.add_task(send_access_mail, destinataire.email, sujet, corps)


@app.post("/projets/{projet_id}/taches/{tache_id}/attribuer")
def projet_tache_attribuer(
    projet_id: int,
    tache_id: int,
    request: Request,
    background: BackgroundTasks,
    member_id: int = Form(0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    tache = _tache_du_projet(db, projet, tache_id)
    vers = _membre_du_projet(projet, member_id)
    # Le proprietaire reattribue n'importe quelle tache ; un membre, les siennes.
    if tache is None or vers is None or not (
            moi.role == PROJET_PROPRIETAIRE or tache.user_id == user.id):
        flash(request, t("Cette tache ne peut pas etre reattribuee."), "error")
        return _retour_projet(projet_id)
    if projets.reattribuer(db, tache, vers):
        _prevenir_attribution(request, background, db, projet, tache, moi, vers)
        flash(request, t("« {0} » est maintenant pour {1}.", tache.title, vers.display_name))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/taches/{tache_id}/retirer")
def projet_tache_retirer(
    projet_id: int,
    tache_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Le proprietaire retire une tache du projet : elle est supprimee, chez
    la personne qui l'avait aussi. Le membre, lui, supprime les siennes
    depuis leur fiche, comme n'importe quelle tache."""
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    tache = _tache_du_projet(db, projet, tache_id)
    if tache is None or moi.role != PROJET_PROPRIETAIRE:
        raise HTTPException(status_code=404)
    adresse = tache.user.email if tache.user else ""
    dossier = upload_root() / f"task_{tache.id}"
    titre = tache.title
    deletions.tache_supprimee(adresse, tache.id)
    db.delete(tache)
    db.commit()
    shutil.rmtree(dossier, ignore_errors=True)
    flash(request, t("« {0} » retiree du projet.", titre))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/inviter")
def projet_inviter(
    projet_id: int,
    request: Request,
    background: BackgroundTasks,
    code: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """3.5 : on invite par User ID (« Thomas0326 »), plus par adresse mail.
    La page dit si le code existe ; pour qu'on ne puisse pas essayer les
    codes a la chaine, CHAQUE essai compte dans la limite, reussi ou non."""
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    if moi.role != PROJET_PROPRIETAIRE:
        raise HTTPException(status_code=404)
    code = une_ligne(code, projets.USER_CODE_MAX).strip()
    if not code:
        flash(request, t("Indique le User ID de la personne."), "error")
        return _retour_projet(projet_id)
    attente = ratelimit.bloque("projet_invite", str(user.id))
    if attente:
        flash(request, ratelimit.message(attente), "error")
        return _retour_projet(projet_id)
    ratelimit.compter("projet_invite", str(user.id))
    inv, cible, raison = projets.inviter_par_code(db, projet, user, code)
    if inv is None:
        flash(request, raison, "error")
        return _retour_projet(projet_id)
    sujet, corps = projets.mail_invitation(projet, moi.display_name, cible)
    background.add_task(send_access_mail, cible.email, sujet, corps)
    flash(request, t("{0} a ete ajoute(e) au projet. La personne le voit dans sa page Projets et doit accepter pour le rejoindre.", cible.user_code))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/invitations/{inv_id}/annuler")
def projet_invitation_annuler(
    projet_id: int,
    inv_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_INVITE, PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    if moi.role != PROJET_PROPRIETAIRE:
        raise HTTPException(status_code=404)
    for m in projet.members:
        if m.id == inv_id and m.status == PROJET_INVITE:
            db.delete(m)
            db.commit()
            flash(request, t("Invitation annulee."))
            break
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/membres/{membre_id}/retirer")
def projet_membre_retirer(
    projet_id: int,
    membre_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    membre = _membre_du_projet(projet, membre_id)
    if moi.role != PROJET_PROPRIETAIRE or membre is None or membre.role == PROJET_PROPRIETAIRE:
        raise HTTPException(status_code=404)
    nom = membre.display_name
    rendues = projets.retirer_membre(db, projet, membre)
    flash(request, t("{0} ne fait plus partie du projet. {1} tache(s) en cours te reviennent.", nom, rendues))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/quitter")
def projet_quitter(
    projet_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    if moi.role == PROJET_PROPRIETAIRE:
        flash(request, t("Tu es proprietaire de ce projet : pour en sortir, supprime-le."), "error")
        return _retour_projet(projet_id)
    nom = projet.name
    projets.retirer_membre(db, projet, moi)
    flash(request, t("Tu as quitte « {0} ». Tes taches en cours sont rendues a son proprietaire ; tes taches terminees te restent.", nom))
    return RedirectResponse("/projets", status_code=303)


@app.post("/projets/{projet_id}/mon-nom")
def projet_mon_nom(
    projet_id: int,
    request: Request,
    display_name: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _projet_ou_404(db, projet_id, user)
    moi.display_name = projets.nettoyer_nom(display_name, user)
    db.commit()
    flash(request, t("Nom mis a jour."))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/renommer")
def projet_renommer(
    projet_id: int,
    request: Request,
    name: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    nom = une_ligne(name, 120).strip()
    if moi.role != PROJET_PROPRIETAIRE or not nom:
        return _retour_projet(projet_id)
    projet.name = nom
    db.commit()
    flash(request, t("Projet renomme."))
    return _retour_projet(projet_id)


@app.post("/projets/{projet_id}/supprimer")
def projet_supprimer(
    projet_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_PROPRIETAIRE
    projet, moi = _projet_ou_404(db, projet_id, user)
    if moi.role != PROJET_PROPRIETAIRE:
        raise HTTPException(status_code=404)
    nom = projet.name
    projets.supprimer_projet(db, projet)
    flash(request, t("Projet « {0} » supprime. Chacun garde ses taches.", nom))
    return RedirectResponse("/projets", status_code=303)



# ===========================================================================
# 3.3 : budget d'un projet (billetterie et depenses). Calculs et droits dans
# budget.py. Chaque route : adhesion au projet (_projet_ou_404), puis l'objet
# vise est rapporte a CE projet -- un identifiant de groupe, de tarif ou de
# depense d'un autre projet donne 404.
# ===========================================================================

def _budget_retour(projet_id: int, ancre: str = "") -> RedirectResponse:
    return RedirectResponse(f"/projets/{projet_id}/budget{ancre}", status_code=303)


def _groupe_du_projet(projet, groupe_id: int):
    for g in projet.groupes:
        if g.id == groupe_id:
            return g
    raise HTTPException(status_code=404)


def _tarif_du_projet(projet, tarif_id: int):
    for tf in projet.tarifs:
        if tf.id == tarif_id:
            return tf
    raise HTTPException(status_code=404)


def _depense_du_projet(projet, depense_id: int):
    for d in projet.depenses:
        if d.id == depense_id:
            return d
    raise HTTPException(status_code=404)


def _budget_ou_404(db: Session, projet_id: int, user: User):
    """3.5 : comme _projet_ou_404, et 404 si le modele du projet n'a pas de
    budget (projet « General ») -- les routes du budget n'existent pas pour
    lui, comme pour un projet inconnu."""
    projet, moi = _projet_ou_404(db, projet_id, user)
    if not modeles_projet.a_budget(projet):
        raise HTTPException(status_code=404)
    return projet, moi


def _exiger_proprio(moi) -> None:
    if not budget.est_proprio(moi):
        raise HTTPException(status_code=404)


def _lire_date(texte: str) -> date | None:
    try:
        return date.fromisoformat((texte or "").strip()[:10])
    except ValueError:
        return None


async def _quantites_du_formulaire(request: Request, projet) -> dict[int, int]:
    """Champs q_<id du tarif> : seuls les tarifs de CE projet sont lus."""
    form = await request.form()
    return {tf.id: budget.lire_quantite(form.get(f"q_{tf.id}")) for tf in projet.tarifs}


def _ecrire_quantites(groupe, valeurs: dict[int, int]) -> None:
    from .models import ProjectGroupeQuantite
    existantes = {q.tarif_id: q for q in groupe.quantites}
    for tarif_id, n in valeurs.items():
        if tarif_id in existantes:
            existantes[tarif_id].quantite = n
        elif n:
            groupe.quantites.append(ProjectGroupeQuantite(tarif_id=tarif_id, quantite=n))


@app.get("/projets/{projet_id}/budget")
def budget_page(
    projet_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    from .models import PROJET_ACTIF
    return templates.TemplateResponse(
        request, "budget.html",
        {
            "user": user,
            "page": "projets",
            "flash": pop_flash(request),
            "projet": projet,
            "moi": moi,
            "proprio": budget.est_proprio(moi),
            "s": budget.synthese(projet),
            "membres": [m for m in projet.members if m.status == PROJET_ACTIF],
            "peut_modifier": lambda g: budget.peut_modifier(moi, g),
        },
    )


@app.post("/projets/{projet_id}/budget/devise")
def budget_devise(
    projet_id: int,
    request: Request,
    devise: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    projet.devise = une_ligne(devise, 8).strip()
    db.commit()
    flash(request, t("Devise enregistree."))
    return _budget_retour(projet_id, "#tarifs")


@app.post("/projets/{projet_id}/budget/tarifs")
def budget_tarif_nouveau(
    projet_id: int,
    request: Request,
    name: str = Form(""),
    prix: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import ProjectTarif
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    nom, montant_ = une_ligne(name, 60).strip(), budget.lire_montant(prix)
    if not nom or montant_ is None:
        flash(request, t("Donne un nom et un prix au tarif."), "error")
    elif len(projet.tarifs) >= budget.MAX_TARIFS:
        flash(request, t("Un projet compte au plus {0} tarifs.", budget.MAX_TARIFS), "error")
    else:
        projet.tarifs.append(ProjectTarif(name=nom, prix=montant_, position=len(projet.tarifs)))
        db.commit()
        flash(request, t("Tarif ajoute."))
    return _budget_retour(projet_id, "#tarifs")


@app.post("/projets/{projet_id}/budget/tarifs/{tarif_id}")
def budget_tarif_modifier(
    projet_id: int,
    tarif_id: int,
    request: Request,
    name: str = Form(""),
    prix: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    tarif = _tarif_du_projet(projet, tarif_id)
    nom, montant_ = une_ligne(name, 60).strip(), budget.lire_montant(prix)
    if not nom or montant_ is None:
        flash(request, t("Donne un nom et un prix au tarif."), "error")
        return _budget_retour(projet_id, "#tarifs")
    tarif.name, tarif.prix = nom, montant_
    # Un prix qui change change ce que chaque groupe doit : les taches
    # d'encaissement suivent.
    for g in projet.groupes:
        budget.fermer_tache_si_solde(db, g)
    db.commit()
    flash(request, t("Tarif mis a jour."))
    return _budget_retour(projet_id, "#tarifs")


@app.post("/projets/{projet_id}/budget/tarifs/{tarif_id}/supprimer")
def budget_tarif_supprimer(
    projet_id: int,
    tarif_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    projet.tarifs.remove(_tarif_du_projet(projet, tarif_id))
    db.flush()
    for g in projet.groupes:
        db.refresh(g, ["quantites"])
        budget.fermer_tache_si_solde(db, g)
    db.commit()
    flash(request, t("Tarif supprime, avec les nombres de personnes saisis pour lui."))
    return _budget_retour(projet_id, "#tarifs")


@app.post("/projets/{projet_id}/budget/groupes")
async def budget_groupe_nouveau(
    projet_id: int,
    request: Request,
    name: str = Form(""),
    responsable_id: int = Form(0),
    responsable_nom: str = Form(""),
    note: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import ProjectGroupe
    projet, moi = _budget_ou_404(db, projet_id, user)
    nom = une_ligne(name, 80).strip()
    if not nom:
        flash(request, t("Donne un nom au groupe."), "error")
        return _budget_retour(projet_id, "#nouveau-groupe")
    if len(projet.groupes) >= budget.MAX_GROUPES:
        flash(request, t("Un projet compte au plus {0} groupes.", budget.MAX_GROUPES), "error")
        return _budget_retour(projet_id)
    groupe = ProjectGroupe(name=nom, note=(note or "")[:2000])
    # Le proprietaire choisit le responsable (un membre, ou un nom libre) ;
    # un membre cree ses propres groupes.
    if budget.est_proprio(moi):
        choisi = _membre_du_projet(projet, responsable_id)
        if choisi is not None:
            groupe.responsable_id = choisi.id
        else:
            groupe.responsable_nom = une_ligne(responsable_nom, 40).strip()
    else:
        groupe.responsable_id = moi.id
    projet.groupes.append(groupe)
    _ecrire_quantites(groupe, await _quantites_du_formulaire(request, projet))
    db.commit()
    flash(request, t("Groupe « {0} » ajoute.", nom))
    return _budget_retour(projet_id, f"#groupe-{groupe.id}")


@app.get("/projets/{projet_id}/budget/groupes/{groupe_id}")
def budget_groupe_page(
    projet_id: int,
    groupe_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import PROJET_ACTIF
    projet, moi = _budget_ou_404(db, projet_id, user)
    groupe = _groupe_du_projet(projet, groupe_id)
    prix = {tf.id: tf.prix for tf in projet.tarifs}
    tache = db.get(Task, groupe.tache_id) if groupe.tache_id else None
    return templates.TemplateResponse(
        request, "budget_groupe.html",
        {
            "user": user,
            "page": "projets",
            "flash": pop_flash(request),
            "projet": projet,
            "moi": moi,
            "proprio": budget.est_proprio(moi),
            "groupe": groupe,
            "ligne": budget.ligne_groupe(groupe, prix),
            "modifiable": budget.peut_modifier(moi, groupe),
            "responsable": budget.responsable_libelle(groupe),
            "membres": [m for m in projet.members if m.status == PROJET_ACTIF],
            "tache": tache,
            "aujourdhui": date.today().isoformat(),
        },
    )


def _groupe_modifiable(db, projet_id, groupe_id, user):
    projet, moi = _budget_ou_404(db, projet_id, user)
    groupe = _groupe_du_projet(projet, groupe_id)
    if not budget.peut_modifier(moi, groupe):
        raise HTTPException(status_code=404)
    return projet, moi, groupe


def _groupe_retour(projet_id: int, groupe_id: int) -> RedirectResponse:
    return RedirectResponse(f"/projets/{projet_id}/budget/groupes/{groupe_id}", status_code=303)


@app.post("/projets/{projet_id}/budget/groupes/{groupe_id}")
async def budget_groupe_modifier(
    projet_id: int,
    groupe_id: int,
    request: Request,
    name: str = Form(""),
    responsable_id: int = Form(0),
    responsable_nom: str = Form(""),
    note: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi, groupe = _groupe_modifiable(db, projet_id, groupe_id, user)
    nom = une_ligne(name, 80).strip()
    if nom:
        groupe.name = nom
    groupe.note = (note or "")[:2000]
    if budget.est_proprio(moi):
        choisi = _membre_du_projet(projet, responsable_id)
        groupe.responsable_id = choisi.id if choisi else None
        groupe.responsable_nom = "" if choisi else une_ligne(responsable_nom, 40).strip()
    _ecrire_quantites(groupe, await _quantites_du_formulaire(request, projet))
    db.flush()
    db.refresh(groupe, ["quantites"])
    budget.fermer_tache_si_solde(db, groupe)
    db.commit()
    flash(request, t("Groupe mis a jour."))
    return _groupe_retour(projet_id, groupe_id)


@app.post("/projets/{projet_id}/budget/groupes/{groupe_id}/supprimer")
def budget_groupe_supprimer(
    projet_id: int,
    groupe_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    groupe = _groupe_du_projet(projet, groupe_id)
    nom = groupe.name
    projet.groupes.remove(groupe)
    db.commit()
    flash(request, t("Groupe « {0} » supprime, avec ses paiements.", nom))
    return _budget_retour(projet_id)


@app.post("/projets/{projet_id}/budget/groupes/{groupe_id}/paiements")
def budget_paiement_nouveau(
    projet_id: int,
    groupe_id: int,
    request: Request,
    montant: str = Form(""),
    recu_le: str = Form(""),
    moyen: str = Form(""),
    note: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import ProjectPaiement
    projet, moi, groupe = _groupe_modifiable(db, projet_id, groupe_id, user)
    cents = budget.lire_montant(montant)
    if not cents:
        flash(request, t("Montant illisible : ecris par exemple 1300 ou 1 300,50."), "error")
        return _groupe_retour(projet_id, groupe_id)
    if len(groupe.paiements) >= budget.MAX_PAIEMENTS:
        flash(request, t("Ce groupe a deja {0} paiements : c'est le maximum.", budget.MAX_PAIEMENTS), "error")
        return _groupe_retour(projet_id, groupe_id)
    groupe.paiements.append(ProjectPaiement(
        montant=cents, recu_le=_lire_date(recu_le) or date.today(),
        moyen=une_ligne(moyen, 30).strip(), note=une_ligne(note, 200).strip(),
        saisi_par=moi.display_name))
    db.flush()
    fermee = budget.fermer_tache_si_solde(db, groupe)
    db.commit()
    flash(request, t("Paiement de {0} enregistre.", budget.montant(cents, projet.devise))
          + (" " + t("Le groupe a tout paye : la tache d'encaissement est terminee.") if fermee else ""))
    return _groupe_retour(projet_id, groupe_id)


@app.post("/projets/{projet_id}/budget/groupes/{groupe_id}/paiements/{paiement_id}/supprimer")
def budget_paiement_supprimer(
    projet_id: int,
    groupe_id: int,
    paiement_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi, groupe = _groupe_modifiable(db, projet_id, groupe_id, user)
    for p in list(groupe.paiements):
        if p.id == paiement_id:
            groupe.paiements.remove(p)
            db.flush()
            budget.fermer_tache_si_solde(db, groupe)
            db.commit()
            flash(request, t("Paiement supprime."))
            break
    return _groupe_retour(projet_id, groupe_id)


@app.post("/projets/{projet_id}/budget/groupes/{groupe_id}/tache")
def budget_groupe_tache(
    projet_id: int,
    groupe_id: int,
    request: Request,
    background: BackgroundTasks,
    deadline: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Cree, chez le responsable du groupe, la tache « Encaisser le reste
    de ... ». Elle se terminera toute seule au dernier paiement."""
    from .models import PROJET_ACTIF, STATUS_DONE
    projet, moi, groupe = _groupe_modifiable(db, projet_id, groupe_id, user)
    resp = groupe.responsable
    if resp is None or resp.status != PROJET_ACTIF:
        flash(request, t("Ce groupe n'a pas de responsable membre du projet : impossible de lui confier une tache."), "error")
        return _groupe_retour(projet_id, groupe_id)
    deja = db.get(Task, groupe.tache_id) if groupe.tache_id else None
    if deja is not None and deja.status != STATUS_DONE:
        flash(request, t("Une tache d'encaissement est deja en cours pour ce groupe."), "error")
        return _groupe_retour(projet_id, groupe_id)
    ligne = budget.ligne_groupe(groupe, {tf.id: tf.prix for tf in projet.tarifs})
    if ligne["reste"] <= 0:
        flash(request, t("Ce groupe a deja tout paye."), "error")
        return _groupe_retour(projet_id, groupe_id)
    echeance = parse_deadline(deadline)
    if echeance is not None and len(deadline.strip()) == 10:
        echeance = echeance.replace(hour=18, minute=0)
    titre = t("Encaisser le reste de {0} ({1})", groupe.name, budget.montant(ligne["reste"], projet.devise))
    tache = projets.ajouter_tache(db, projet, resp, titre, echeance, 15)
    groupe.tache_id = tache.id
    db.commit()
    _prevenir_attribution(request, background, db, projet, tache, moi, resp)
    flash(request, t("Tache creee pour {0}. Elle se terminera toute seule quand le groupe aura tout paye.", resp.display_name))
    return _groupe_retour(projet_id, groupe_id)


def _lire_depense(depense, libelle, categorie, prevu, reel, payee, note) -> bool:
    lib = une_ligne(libelle, 120).strip()
    p = budget.lire_montant(prevu)
    if not lib:
        return False
    depense.libelle = lib
    depense.categorie = une_ligne(categorie, 40).strip()
    depense.prevu = p or 0
    depense.reel = budget.lire_montant(reel) if (reel or "").strip() else None
    depense.payee = bool(payee)
    depense.note = une_ligne(note, 200).strip()
    return True


@app.post("/projets/{projet_id}/budget/depenses")
def budget_depense_nouvelle(
    projet_id: int,
    request: Request,
    libelle: str = Form(""),
    categorie: str = Form(""),
    prevu: str = Form(""),
    reel: str = Form(""),
    payee: str = Form(""),
    note: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from .models import ProjectDepense
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    if len(projet.depenses) >= budget.MAX_DEPENSES:
        flash(request, t("Un projet compte au plus {0} depenses.", budget.MAX_DEPENSES), "error")
        return _budget_retour(projet_id, "#depenses")
    depense = ProjectDepense()
    if not _lire_depense(depense, libelle, categorie, prevu, reel, payee, note):
        flash(request, t("Donne un libelle a la depense."), "error")
        return _budget_retour(projet_id, "#depenses")
    projet.depenses.append(depense)
    db.commit()
    flash(request, t("Depense ajoutee."))
    return _budget_retour(projet_id, "#depenses")


@app.post("/projets/{projet_id}/budget/depenses/{depense_id}")
def budget_depense_modifier(
    projet_id: int,
    depense_id: int,
    request: Request,
    libelle: str = Form(""),
    categorie: str = Form(""),
    prevu: str = Form(""),
    reel: str = Form(""),
    payee: str = Form(""),
    note: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    depense = _depense_du_projet(projet, depense_id)
    if _lire_depense(depense, libelle, categorie, prevu, reel, payee, note):
        db.commit()
        flash(request, t("Depense mise a jour."))
    else:
        flash(request, t("Donne un libelle a la depense."), "error")
    return _budget_retour(projet_id, "#depenses")


@app.post("/projets/{projet_id}/budget/depenses/{depense_id}/supprimer")
def budget_depense_supprimer(
    projet_id: int,
    depense_id: int,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    _exiger_proprio(moi)
    projet.depenses.remove(_depense_du_projet(projet, depense_id))
    db.commit()
    flash(request, t("Depense supprimee."))
    return _budget_retour(projet_id, "#depenses")


@app.get("/projets/{projet_id}/budget/export.xlsx")
def budget_export(
    projet_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    projet, moi = _budget_ou_404(db, projet_id, user)
    nom = re.sub(r"[^A-Za-z0-9_-]+", "-", unicodedata.normalize("NFKD", projet.name)
                 .encode("ascii", "ignore").decode()).strip("-")[:60] or "projet"
    return Response(
        budget.exporter(projet),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="budget-{nom}.xlsx"',
                 "Cache-Control": "no-store"},
    )
