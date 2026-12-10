"""Budget d'un projet partage (3.3) : billetterie et depenses.

Ce que ca remplace : le tableur d'une fete -- des groupes, un nombre de
personnes par tarif, qui encaisse, qui a paye combien, les sous-totaux par
responsable, puis les depenses prevues et reelles et le resultat.

Montants : entiers en CENTIMES partout (voir models.py). On lit ce que les
gens tapent (« 1 300 », « 1,300 », « 1300.50 », « € 1 300 ») et on affiche
dans la langue de la page.

Droits (en plus de l'adhesion au projet, verifiee par main.py) :
  - proprietaire : tout (tarifs, devise, depenses, tous les groupes) ;
  - membre : cree des groupes (il en devient responsable), modifie les
    groupes dont il est responsable et y saisit les paiements. Il VOIT tout
    le budget : c'est l'outil de l'equipe qui organise.
"""

import io
import re
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from . import i18n
from .i18n import t
from .models import (
    PROJET_ACTIF,
    PROJET_PROPRIETAIRE,
    STATUS_DONE,
    Project,
    ProjectGroupe,
    ProjectMember,
    Task,
)

MONTANT_MAX = 10**11          # 1 milliard d'unites : au-dela, faute de frappe
QUANTITE_MAX = 10000
MAX_TARIFS = 12
MAX_GROUPES = 300
MAX_DEPENSES = 300
MAX_PAIEMENTS = 200           # par groupe
NBSP = " "


# --- montants ----------------------------------------------------------------

def lire_montant(texte) -> int | None:
    """Texte saisi -> centimes, ou None si illisible ou vide.

    Separateurs : le DERNIER point ou virgule suivi d'exactement 1 ou 2
    chiffres est la decimale (« 1300,5 », « 1 300.50 ») ; sinon ce sont des
    milliers (« 1,300 », « 1.300 »). Espaces et symbole de devise ignores.
    """
    brut = re.sub(r"[^0-9.,]", "", str(texte or ""))
    if not brut or not re.search(r"\d", brut):
        return None
    entier, decimales = brut, ""
    m = re.search(r"[.,](\d{1,2})$", brut)
    if m:
        entier, decimales = brut[: m.start()], m.group(1)
    entier = re.sub(r"[.,]", "", entier) or "0"
    try:
        cents = int(entier) * 100 + int((decimales + "00")[:2])
    except ValueError:
        return None
    return cents if 0 <= cents <= MONTANT_MAX else None


def lire_quantite(texte) -> int:
    try:
        q = int(str(texte or "0").strip() or 0)
    except ValueError:
        return 0
    return max(0, min(q, QUANTITE_MAX))


def montant(cents: int | None, devise: str = "") -> str:
    """130000 -> « € 1 300 » (fr) ou « € 1,300 » (en) ; les centimes ne
    s'affichent que s'il y en a. Negatif : « -€ 50 » (trop percu, deficit)."""
    if cents is None:
        return "--"
    signe = "-" if cents < 0 else ""
    unites, reste = divmod(abs(int(cents)), 100)
    fr = i18n.langue() == "fr"
    corps = f"{unites:,}".replace(",", NBSP if fr else ",")
    if reste:
        corps += ("," if fr else ".") + f"{reste:02d}"
    return f"{signe}{devise}{NBSP}{corps}".strip(NBSP) if devise else f"{signe}{corps}"


def saisie(cents: int | None) -> str:
    """Valeur pre-remplie d'un champ : « 1300 » ou « 1300.50 », sans
    separateur de milliers, relue sans ambiguite par lire_montant."""
    if cents is None:
        return ""
    unites, reste = divmod(int(cents), 100)
    return f"{unites}.{reste:02d}" if reste else str(unites)


# --- droits ------------------------------------------------------------------

def est_proprio(moi: ProjectMember) -> bool:
    return moi.role == PROJET_PROPRIETAIRE


def peut_modifier(moi: ProjectMember, groupe: ProjectGroupe) -> bool:
    return est_proprio(moi) or groupe.responsable_id == moi.id


def responsable_libelle(groupe: ProjectGroupe) -> str:
    r = groupe.responsable
    if r is not None and r.status == PROJET_ACTIF:
        return r.display_name
    return groupe.responsable_nom or t("Sans responsable")


def liberer_responsable(db: Session, membre: ProjectMember) -> None:
    """Un membre quitte le projet : ses groupes gardent son nom en texte
    (le tableau reste lisible), mais il n'en est plus responsable."""
    for g in db.query(ProjectGroupe).filter(ProjectGroupe.responsable_id == membre.id):
        g.responsable_nom = membre.display_name
        g.responsable_id = None


# --- calculs -----------------------------------------------------------------

def quantites(groupe: ProjectGroupe) -> dict[int, int]:
    return {q.tarif_id: q.quantite for q in groupe.quantites}


def du(groupe: ProjectGroupe, prix: dict[int, int]) -> int:
    return sum(q.quantite * prix.get(q.tarif_id, 0) for q in groupe.quantites)


def paye(groupe: ProjectGroupe) -> int:
    return sum(p.montant for p in groupe.paiements)


def ligne_groupe(groupe: ProjectGroupe, prix: dict[int, int]) -> dict:
    d, p = du(groupe, prix), paye(groupe)
    return {
        "groupe": groupe,
        "quantites": quantites(groupe),
        "personnes": sum(q.quantite for q in groupe.quantites),
        "du": d,
        "paye": p,
        "reste": d - p,
        "solde": d > 0 and p >= d,
    }


def _vide() -> dict:
    return {"personnes": 0, "du": 0, "paye": 0, "reste": 0, "par_tarif": {}}


def _ajouter(total: dict, ligne: dict) -> None:
    for k in ("personnes", "du", "paye", "reste"):
        total[k] += ligne[k]
    for tid, q in ligne["quantites"].items():
        total["par_tarif"][tid] = total["par_tarif"].get(tid, 0) + q


def synthese(projet: Project) -> dict:
    """Tout le budget, calcule une fois : la page, l'export et les tests
    lisent la meme chose.

    Groupes ranges par responsable, avec un sous-total chacun -- le
    « SOUS TOTAL MC » du tableur. Resultat :
      - prevu : recette attendue - depenses (le reel quand il est connu,
        sinon le prevu) ;
      - a ce jour : encaisse - depenses deja payees.
    """
    prix = {tf.id: tf.prix for tf in projet.tarifs}
    blocs: dict[str, dict] = {}
    total = _vide()
    for g in projet.groupes:
        ligne = ligne_groupe(g, prix)
        nom = responsable_libelle(g)
        bloc = blocs.setdefault(nom, {"responsable": nom, "groupes": [], "total": _vide()})
        bloc["groupes"].append(ligne)
        _ajouter(bloc["total"], ligne)
        _ajouter(total, ligne)
    depenses = list(projet.depenses)
    prevu = sum(d.prevu for d in depenses)
    engage = sum(d.reel if d.reel is not None else d.prevu for d in depenses)
    reel_connu = sum(d.reel for d in depenses if d.reel is not None)
    payees = sum((d.reel if d.reel is not None else d.prevu) for d in depenses if d.payee)
    return {
        "tarifs": [
            {"tarif": tf, "personnes": total["par_tarif"].get(tf.id, 0),
             "montant": total["par_tarif"].get(tf.id, 0) * tf.prix}
            for tf in projet.tarifs
        ],
        "blocs": sorted(blocs.values(), key=lambda b: (b["responsable"] == t("Sans responsable"),
                                                       b["responsable"].lower())),
        "total": total,
        "depenses": depenses,
        "depenses_prevu": prevu,
        "depenses_engage": engage,
        "depenses_reel": reel_connu,
        "depenses_payees": payees,
        "resultat_prevu": total["du"] - engage,
        "resultat_actuel": total["paye"] - payees,
        "pour_cent": round(total["paye"] * 100 / total["du"]) if total["du"] > 0 else 0,
    }


def fermer_tache_si_solde(db: Session, groupe: ProjectGroupe) -> bool:
    """Le groupe a tout paye : la tache « Encaisser le reste » se termine
    toute seule. Rouverte si un paiement est retire et qu'il manque encore."""
    tache = db.get(Task, groupe.tache_id) if groupe.tache_id else None
    if tache is None:
        return False
    prix = {tf.id: tf.prix for tf in groupe.project.tarifs}
    solde = du(groupe, prix) - paye(groupe) <= 0
    if solde and tache.status != STATUS_DONE:
        tache.status = STATUS_DONE
        tache.completed_at = datetime.now()
        return True
    if not solde and tache.status == STATUS_DONE:
        tache.status = "todo"
        tache.completed_at = None
    return False


# --- export Excel ------------------------------------------------------------
#
# Un .xlsx est un zip de fichiers XML. On l'ecrit a la main plutot que
# d'ajouter openpyxl : aucune dependance de plus a installer sur le serveur.
# Les textes sont ecrits en « inlineStr » : une valeur qui commence par « = »
# reste du texte, jamais une formule (pas d'injection de formule).

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _txt(v) -> str:
    return escape(_CTRL.sub("", str(v)))


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _feuille(lignes: list[list], largeurs: list[int]) -> str:
    """lignes : listes de valeurs ; une valeur peut etre (valeur, style).
    Styles : 0 normal, 1 gras, 2 montant, 3 montant gras, 4 date."""
    rows = []
    for i, ligne in enumerate(lignes, start=1):
        cells = []
        for j, v in enumerate(ligne, start=1):
            style = 0
            if isinstance(v, tuple):
                v, style = v
            ref = f"{_col(j)}{i}"
            if v is None or v == "":
                if style:
                    cells.append(f'<c r="{ref}" s="{style}"/>')
                continue
            if isinstance(v, bool):
                v = t("oui") if v else t("non")
            if isinstance(v, date):
                serie = (v - date(1899, 12, 30)).days
                cells.append(f'<c r="{ref}" s="4"><v>{serie}</v></c>')
            elif isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}" s="{style}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_txt(v)}</t></is></c>')
        rows.append(f'<row r="{i}">{"".join(cells)}</row>')
    cols = "".join(f'<col min="{k}" max="{k}" width="{w}" customWidth="1"/>'
                   for k, w in enumerate(largeurs, start=1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData></worksheet>')


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00"/>'
    '<numFmt numFmtId="165" formatCode="dd/mm/yyyy"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="5">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="164" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>'
)


def _nom_feuille(nom: str) -> str:
    return re.sub(r"[\[\]:*?/\\]", "", nom)[:31] or "Feuille"


def classeur(feuilles: list[tuple[str, str]]) -> bytes:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(feuilles) + 1))
                   + '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{_txt(_nom_feuille(n))}" sheetId="{i}" r:id="rId{i}"/>'
                             for i, (n, _) in enumerate(feuilles, start=1))
                   + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(feuilles) + 1))
                   + f'<Relationship Id="rId{len(feuilles) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>')
        z.writestr("xl/styles.xml", _STYLES)
        for i, (_, xml) in enumerate(feuilles, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)
    return tampon.getvalue()


def _u(cents: int | None):
    """Centimes -> unites pour Excel (nombre, pas texte : les sommes marchent)."""
    if cents is None:
        return None
    return cents // 100 if cents % 100 == 0 else cents / 100


def exporter(projet: Project) -> bytes:
    """Quatre feuilles : Resume, Groupes (comme le tableur d'origine, avec
    un sous-total par responsable), Paiements, Depenses."""
    s = synthese(projet)
    tarifs = list(projet.tarifs)
    dev = projet.devise

    resume = [[(projet.name, 1)], [],
              [(t("Tarif"), 1), (t("Prix ({0})", dev), 1), (t("Personnes"), 1), (t("Montant ({0})", dev), 1)]]
    for x in s["tarifs"]:
        resume.append([x["tarif"].name, (_u(x["tarif"].prix), 2), x["personnes"], (_u(x["montant"]), 2)])
    resume += [
        [],
        [(t("Recette attendue"), 1), (_u(s["total"]["du"]), 3)],
        [t("Encaisse"), (_u(s["total"]["paye"]), 2)],
        [t("Reste a encaisser"), (_u(s["total"]["reste"]), 2)],
        [],
        [(t("Depenses (reel si connu, sinon prevu)"), 1), (_u(s["depenses_engage"]), 3)],
        [t("Depenses deja payees"), (_u(s["depenses_payees"]), 2)],
        [],
        [(t("Resultat prevu"), 1), (_u(s["resultat_prevu"]), 3)],
        [(t("Resultat a ce jour"), 1), (_u(s["resultat_actuel"]), 3)],
    ]

    entete = [(t("Responsable du groupe"), 1), (t("Groupe"), 1)] + [(tf.name, 1) for tf in tarifs] + [
        (t("Personnes"), 1), (t("Du ({0})", dev), 1), (t("Paye ({0})", dev), 1),
        (t("Reste ({0})", dev), 1), (t("Note"), 1)]
    groupes = [entete]
    for bloc in s["blocs"]:
        for ligne in bloc["groupes"]:
            g = ligne["groupe"]
            groupes.append([bloc["responsable"], g.name]
                           + [ligne["quantites"].get(tf.id, 0) or None for tf in tarifs]
                           + [ligne["personnes"], (_u(ligne["du"]), 2), (_u(ligne["paye"]), 2),
                              (_u(ligne["reste"]), 2), g.note])
        b = bloc["total"]
        groupes.append([(t("Sous-total {0}", bloc["responsable"]), 1), ""]
                       + [(b["par_tarif"].get(tf.id, 0) or None, 1) for tf in tarifs]
                       + [(b["personnes"], 1), (_u(b["du"]), 3), (_u(b["paye"]), 3), (_u(b["reste"]), 3)])
        groupes.append([])
    tt = s["total"]
    groupes.append([(t("TOTAL"), 1), ""] + [(tt["par_tarif"].get(tf.id, 0) or None, 1) for tf in tarifs]
                   + [(tt["personnes"], 1), (_u(tt["du"]), 3), (_u(tt["paye"]), 3), (_u(tt["reste"]), 3)])

    paiements = [[(t("Date"), 1), (t("Groupe"), 1), (t("Responsable du groupe"), 1), (t("Montant ({0})", dev), 1),
                  (t("Moyen"), 1), (t("Saisi par"), 1), (t("Note"), 1)]]
    for g in projet.groupes:
        for p in g.paiements:
            paiements.append([p.recu_le, g.name, responsable_libelle(g), (_u(p.montant), 2),
                              p.moyen, p.saisi_par, p.note])

    depenses = [[(t("Depense"), 1), (t("Categorie"), 1), (t("Prevu ({0})", dev), 1),
                 (t("Reel ({0})", dev), 1), (t("Payee"), 1), (t("Note"), 1)]]
    for d in s["depenses"]:
        depenses.append([d.libelle, d.categorie, (_u(d.prevu), 2), (_u(d.reel), 2), d.payee, d.note])
    depenses.append([(t("TOTAL"), 1), "", (_u(s["depenses_prevu"]), 3), (_u(s["depenses_reel"]), 3)])

    return classeur([
        (t("Resume"), _feuille(resume, [34, 14, 12, 16])),
        (t("Groupes"), _feuille(groupes, [24, 28] + [12] * len(tarifs) + [11, 14, 14, 14, 30])),
        (t("Paiements"), _feuille(paiements, [12, 28, 20, 14, 14, 16, 30])),
        (t("Depenses"), _feuille(depenses, [30, 18, 14, 14, 9, 30])),
    ])
