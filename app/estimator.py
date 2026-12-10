"""Estimation apprise a partir de l'historique.

Principe : quand une tache est terminee, on enregistre le temps reel.
Pour une nouvelle tache, on propose une moyenne ponderee des dernieres
durees reelles comparables -- les taches recentes pesent plus lourd que
les anciennes.

Trois niveaux de precision, du plus fin au plus grossier :

  1. meme categorie ET meme type      (Prestations / Reparation)
  2. meme categorie, tous types       (Prestations)
  3. toutes categories                (dernier recours)

Tout est ramene a une duree PAR UNITE avant d'etre moyenne, puis
remultiplie par la quantite demandee. Sans cela, une tache portant sur
10 unites ecraserait la moyenne d'une tache n'en portant qu'une.

2.9 : base + par unite. Le calcul proportionnel suppose qu'une fete pour
100 personnes prend dix fois une fete pour 10. Faux : trouver la salle ou
faire le planning ne depend pas du nombre d'invites. Des que l'historique
contient des quantites assez differentes (voir _lineaire), on separe une
part fixe et une part par unite :  duree = base + par_unite x quantite.
Sinon, ou si le resultat n'a pas de sens (base negative, duree qui
baisse quand la quantite monte), on garde le calcul proportionnel.

Pas de machine learning : sur des donnees personnelles (quelques dizaines
de taches), une moyenne ponderee robuste bat n'importe quel modele.
"""

from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import STATUS_DONE, Task

HISTORY_SIZE = 12      # nombre de taches terminees prises en compte
DECAY = 0.85           # poids de la tache n-1 par rapport a la n
MIN_SAMPLES = 2        # en dessous, on n'affiche pas de suggestion "apprise"


def _keep(values: list[float]) -> list[tuple[int, float]]:
    """Ecarte les valeurs aberrantes, en conservant l'indice de recence."""
    med = median(values)
    # on ignore ce qui depasse 3x la mediane (la tache exceptionnelle qui a derape)
    kept = [(i, v) for i, v in enumerate(values) if med == 0 or v <= med * 3]
    return kept or list(enumerate(values))


def _weighted_average(values: list[float]) -> int:
    """Moyenne ponderee par recence, avec retrait des valeurs aberrantes."""
    if not values:
        return 0

    total_weight = 0.0
    total = 0.0
    for i, value in _keep(values):
        weight = DECAY**i           # i = 0 pour la plus recente
        total += value * weight
        total_weight += weight
    return round(total / total_weight)


def _spread(values: list[float], average: float) -> int:
    """Ecart moyen a la suggestion, sur les memes valeurs qu'elle.

    C'est l'ecart absolu moyen et non l'ecart-type : sur huit mesures, la
    mise au carre de l'ecart-type donne un poids demesure a la seule tache
    qui a derape, alors que c'est precisement ce qu'on cherche a mesurer
    sans le dramatiser. L'ecart absolu se lit aussi directement -- « 2 h
    plus ou moins 20 min » veut dire ce qu'il semble vouloir dire.

    Renvoie 0 avec moins de deux mesures : un ecart calcule sur un seul
    point vaudrait toujours zero et laisserait croire a une precision
    parfaite.
    """
    kept = [v for _, v in _keep(values)]
    if len(kept) < 2:
        return 0
    return round(sum(abs(v - average) for v in kept) / len(kept))


# Seuils de dispersion, exprimes en part de la duree suggeree. A 15 %, une
# suggestion de 2 h varie de plus ou moins 18 min d'une fois sur l'autre :
# on peut s'engager dessus. Au-dela de 35 %, la moyenne ne veut plus dire
# grand-chose et il vaut mieux que ca se voie.
CONFIDENCE_TIGHT = 0.15
CONFIDENCE_LOOSE = 0.35


def _niveau(ratio: float, samples: int) -> str:
    """Fiabilite a partir de l'ecart relatif (ecart / duree) et du nombre
    de mesures. Partage par les deux calculs."""
    if samples < 4:
        return "thin"
    if ratio <= CONFIDENCE_TIGHT:
        return "tight"
    if ratio <= CONFIDENCE_LOOSE:
        return "fair"
    return "loose"


def confidence_of(average: float, spread: float, samples: int) -> str:
    """Qualifie la suggestion : fiable, moyenne, dispersee, ou insuffisante.

    Le nombre de mesures compte autant que la dispersion : deux taches qui
    tombent juste ne prouvent rien, elles n'ont simplement pas encore eu
    l'occasion de diverger.
    """
    if samples < MIN_SAMPLES or not average:
        return "none"
    return _niveau(spread / average, samples)


# Calcul « base + par unite » : il faut au moins trois taches, et des
# quantites qui vont du simple au double au minimum. Avec 10 et 12
# personnes, la pente serait tiree de deux points presque confondus : un
# petit ecart de temps donnerait une part par personne delirante.
LINEAR_MIN_SAMPLES = 3
LINEAR_MIN_RANGE = 2.0


def _mesures(
    db: Session,
    user_id: int,
    category_id: int | None,
    variant: str | None,
) -> list[tuple[float, int]]:
    """(minutes reelles, quantite), de la plus recente a la plus ancienne."""
    stmt = (
        select(Task.actual_minutes, Task.quantity)
        .where(
            Task.user_id == user_id,
            Task.status == STATUS_DONE,
            Task.actual_minutes.is_not(None),
            Task.actual_minutes > 0,
        )
        .order_by(Task.completed_at.desc())
        .limit(HISTORY_SIZE)
    )
    if category_id is not None:
        stmt = stmt.where(Task.category_id == category_id)
    if variant:
        stmt = stmt.where(func.lower(Task.variant) == variant.strip().lower())

    return [(float(minutes), max(quantity or 1, 1)) for minutes, quantity in db.execute(stmt).all()]


def _per_unit_durations(
    db: Session,
    user_id: int,
    category_id: int | None,
    variant: str | None,
) -> list[float]:
    """Durees reelles ramenees a l'unite, de la plus recente a la plus ancienne."""
    return [m / q for m, q in _mesures(db, user_id, category_id, variant)]


def _droite(points: list[tuple[float, int]]) -> tuple[float, float] | None:
    """(base, par_unite) par moindres carres ponderes par la recence (meme
    DECAY que la moyenne), ou None si les quantites sont toutes egales."""
    poids = [DECAY**i for i in range(len(points))]
    total = sum(poids)
    q_moy = sum(w * q for w, (_, q) in zip(poids, points)) / total
    m_moy = sum(w * m for w, (m, _) in zip(poids, points)) / total
    var = sum(w * (q - q_moy) ** 2 for w, (_, q) in zip(poids, points))
    if var <= 0:
        return None
    pente = sum(w * (q - q_moy) * (m - m_moy) for w, (m, q) in zip(poids, points)) / var
    return m_moy - pente * q_moy, pente


# Une tache dont le temps reel s'eloigne de la droite de plus de 100 % de
# la duree prevue (plus du double, ou presque rien) a derape : elle est
# ecartee, une seule, et la droite recalculee sans elle.
LINEAR_OUTLIER = 1.0


def _lineaire(mesures: list[tuple[float, int]]) -> dict | None:
    """Ajuste  duree = base + par_unite x quantite  sur l'historique.

    La droite la plus simple a expliquer, et elle s'affiche telle quelle
    (« 2 h de base + 6 min par personne »).

    Les taches aberrantes ne sont PAS filtrees comme dans la moyenne (duree
    par unite au-dela de 3 fois la mediane) : avec une part fixe, une petite
    quantite a normalement une duree par unite bien plus forte -- 1 document
    en 30 min contre 2 min par document sur 50 -- et ce filtre ecarterait
    justement les taches qui permettent de voir la base. On ajuste donc
    d'abord, puis on retire au plus une tache tres loin de la droite.

    Renvoie None -- et l'appelant garde le calcul proportionnel -- si :
      - moins de LINEAR_MIN_SAMPLES taches, ou quantites trop proches ;
      - base sous la minute : le proportionnel dit deja la meme chose ;
      - base negative : le proportionnel explique mieux les donnees ;
      - part par unite nulle ou negative : la quantite ne joue pas, ou les
        donnees se contredisent ; dans les deux cas, pas de droite a montrer.
    """
    if len(mesures) < LINEAR_MIN_SAMPLES:
        return None
    points = list(mesures)

    def portee(pts):
        qs = [q for _, q in pts]
        return max(qs) >= LINEAR_MIN_RANGE * min(qs)

    if not portee(points):
        return None
    ajuste = _droite(points)
    if ajuste is None:
        return None

    def relatif(m, q, base, pente):
        prevu = base + pente * q
        return abs(m - prevu) / prevu if prevu > 0 else float("inf")

    if len(points) > LINEAR_MIN_SAMPLES:
        ecarts = [relatif(m, q, *ajuste) for m, q in points]
        pire = max(range(len(points)), key=lambda k: ecarts[k])
        if ecarts[pire] > LINEAR_OUTLIER:
            reste = points[:pire] + points[pire + 1:]
            nouveau = _droite(reste) if portee(reste) else None
            if nouveau is not None:
                points, ajuste = reste, nouveau

    base, pente = ajuste
    if pente <= 0 or base < 1:
        return None

    # Ecart moyen entre la droite et le temps reel, en minutes, et rapporte
    # a la duree prevue pour la fiabilite.
    residus = [abs(m - (base + pente * q)) for m, q in points]
    relatifs = [relatif(m, q, base, pente) for m, q in points]
    return {
        "base": base,
        "pente": pente,
        "ecart": sum(residus) / len(residus),
        "ecart_relatif": sum(relatifs) / len(relatifs),
        "n": len(points),
        "q_max": max(q for _, q in points),
    }


def suggest_minutes(
    db: Session,
    user_id: int,
    category_id: int | None,
    variant: str | None = None,
    quantity: int = 1,
) -> dict:
    """Renvoie une suggestion de duree, deja multipliee par la quantite.

    basis vaut :
      - "variant"  : appris sur ce type precis dans cette categorie
      - "category" : appris sur la categorie, tous types confondus
      - "global"   : pas assez d'historique, moyenne toutes categories
      - "none"     : aucune donnee, l'utilisateur estime lui-meme
    """
    quantity = max(int(quantity or 1), 1)

    attempts = [
        ("variant", variant, category_id),
        ("category", None, category_id),
        ("global", None, None),
    ]

    for basis, wanted_variant, wanted_category in attempts:
        if basis == "variant" and not (variant and category_id):
            continue
        mesures = _mesures(db, user_id, wanted_category, wanted_variant)
        if len(mesures) < MIN_SAMPLES:
            continue

        # Le calcul « base + par unite » n'a de sens qu'a l'interieur d'une
        # categorie : toutes categories confondues, les quantites ne parlent
        # pas de la meme chose (des personnes ici, des documents la).
        droite = _lineaire(mesures) if wanted_category is not None else None
        if droite:
            ecart = round(droite["ecart"])
            return {
                "minutes": round(droite["base"] + droite["pente"] * quantity),
                "model": "base",
                "base": round(droite["base"]),
                # Une decimale : 0,4 min par document est une vraie valeur.
                "per_unit": round(droite["pente"], 1),
                "quantity": quantity,
                "samples": droite["n"],
                "basis": basis,
                "variant": variant or "",
                # L'ecart vient deja en minutes sur la duree totale : il ne
                # se multiplie pas par la quantite.
                "spread": ecart,
                "spread_total": ecart,
                "confidence": _niveau(droite["ecart_relatif"], droite["n"]),
                # Au-dela de la plus grande quantite deja vue, la droite est
                # prolongee : on le dit plutot que de feindre la certitude.
                "beyond": quantity > droite["q_max"],
                "max_seen": droite["q_max"],
            }

        durations = [m / q for m, q in mesures]
        per_unit = _weighted_average(durations)
        spread = _spread(durations, per_unit)
        return {
            "minutes": per_unit * quantity,
            "model": "unit",
            "base": 0,
            "per_unit": per_unit,
            "quantity": quantity,
            "samples": len(durations),
            "basis": basis,
            "variant": variant or "",
            "spread": spread,
            "spread_total": spread * quantity,
            "confidence": confidence_of(per_unit, spread, len(durations)),
            "beyond": False,
            "max_seen": None,
        }

    return {
        "minutes": None,
        "model": "none",
        "base": 0,
        "beyond": False,
        "max_seen": None,
        "per_unit": None,
        "quantity": quantity,
        "samples": 0,
        "basis": "none",
        "variant": variant or "",
        "spread": 0,
        "spread_total": 0,
        "confidence": "none",
    }


def estimation_bias(db: Session, user_id: int) -> dict | None:
    """Compare estime et reel : sur-estimes-tu ou sous-estimes-tu ?

    Renvoie None tant qu'il n'y a pas au moins 3 taches comparables.
    """
    rows = db.execute(
        select(Task.estimated_minutes, Task.actual_minutes)
        .where(
            Task.user_id == user_id,
            Task.status == STATUS_DONE,
            Task.estimated_minutes.is_not(None),
            Task.actual_minutes.is_not(None),
            Task.estimated_minutes > 0,
        )
        .order_by(Task.completed_at.desc())
        .limit(30)
    ).all()

    if len(rows) < 3:
        return None

    estimated = sum(r[0] for r in rows)
    actual = sum(r[1] for r in rows)
    if estimated == 0:
        return None

    ratio = actual / estimated
    return {
        "ratio": ratio,
        "percent": round((ratio - 1) * 100),
        "samples": len(rows),
        "estimated_total": estimated,
        "actual_total": actual,
    }
