"""Tournage du guide « Fete » : chaque etape est faite dans la vraie
application, puis photographiee avec sa legende et l'element encadre.

    python3 tournage_fete.py DOSSIER [fr|en]

La langue choisit l'interface (bouton FR/EN de l'app), les donnees de
demonstration et les legendes. Sortie : DOSSIER/NN.jpg + DOSSIER/plan.json.
"""
import json
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8766"
OUT = pathlib.Path(sys.argv[1])
LANG = sys.argv[2] if len(sys.argv) > 2 else "fr"

TEXTES = {
    "fr": {
        "titre": ("Organiser une fête", "Inviter les organisateurs, fixer les tarifs, suivre qui vient "
                  "et l'argent reçu, noter les dépenses."),
        "fin": ("C'est prêt !", "Chaque organisateur voit les mêmes chiffres. Ce guide reste "
                "disponible avec le bouton « Guide d'utilisation : Fête »."),
        "projet": "Fête de fin d'année", "sarah": "Sarah",
        "groupes": ["Famille Dupont", "Amis du club", "Collègues"],
        "moyens": ["Carte", "Espèces"], "depense": ("Location de la salle", "Salle"),
        "date_vide": "jj/mm/aaaa",
        "l1": ("Crée le projet : choisis la catégorie « Fête » et donne-lui un nom.",
               "Page Projets, carte « Nouveau projet »."),
        "l2a": ("Chaque organisateur te donne son User ID.",
                "Il est affiché en haut à droite de sa page Projets."),
        "l2b": ("Ajoute-le au projet avec son User ID, puis « Inviter ».",
                "Il accepte l'invitation depuis sa page Projets."),
        "l3": ("Ouvre « Budget et participants ».", "Tout l'argent de la fête se gère sur cette page."),
        "l4a": ("Ajoute un tarif par prix : Adulte, Enfant…", "Nom du tarif, prix, puis « Ajouter le tarif »."),
        "tarifs": ["Adulte", "Enfant"],
        "l4b": ("Tes tarifs sont prêts.", "Tu peux corriger un prix plus tard : tout se recalcule."),
        "l5a": ("Ajoute un groupe par famille ou bande d'amis.",
                "Le nombre de personnes à chaque tarif, et qui encaisse leur argent."),
        "l5b": ("Le tableau compte les personnes et la recette attendue.",
                "Et ce qui reste à encaisser, groupe par groupe. Clique sur un groupe pour l'ouvrir."),
        "l6a": ("Argent reçu ? Ouvre le groupe et enregistre le paiement.",
                "Montant, date et moyen (espèces, carte, virement…)."),
        "l6b": ("Paiement en plusieurs fois ? Aucun souci.",
                "Le reste à payer du groupe est suivi automatiquement."),
        "l6c": ("Un groupe qui a tout payé est coché ✓.", "Les totaux se mettent à jour à chaque paiement."),
        "l7": ("Note tes dépenses : salle, DJ, traiteur…",
               "Le prévu sert au budget ; le réel le remplace une fois connu."),
        "l8": ("Suis le résultat à tout moment, et télécharge tout en Excel.",
               "Résultat prévu et résultat à ce jour, en direct."),
    },
    "en": {
        "titre": ("Organising a party", "Invite the organisers, set the prices, follow who is coming "
                  "and the money received, record the expenses."),
        "fin": ("You're all set!", "Every organiser sees the same figures. This guide stays "
                "available with the “User guide: Party” button."),
        "projet": "End-of-year party", "sarah": "Sarah",
        "groupes": ["Smith family", "Club friends", "Colleagues"],
        "moyens": ["Card", "Cash"], "depense": ("Hall rental", "Venue"),
        "date_vide": "dd/mm/yyyy",
        "l1": ("Create the project: choose the “Party” category and give it a name.",
               "Projects page, “New project” card."),
        "l2a": ("Each organiser gives you their User ID.",
                "It is shown at the top right of their Projects page."),
        "l2b": ("Add them to the project with their User ID, then “Invite”.",
                "They accept the invitation from their Projects page."),
        "l3": ("Open “Budget and guests”.", "All the party's money is managed on this page."),
        "l4a": ("Add one price per rate: Adult, Child…", "Name of the rate, price, then “Add the price”."),
        "tarifs": ["Adult", "Child"],
        "l4b": ("Your prices are ready.", "You can change a price later: everything is recalculated."),
        "l5a": ("Add one group per family or group of friends.",
                "The number of people at each price, and who collects their money."),
        "l5b": ("The table counts the people and the expected income.",
                "And what is left to collect, group by group. Click a group to open it."),
        "l6a": ("Money received? Open the group and record the payment.",
                "Amount, date and method (cash, card, bank transfer…)."),
        "l6b": ("Paying in several instalments? No problem.",
                "What the group still owes is tracked automatically."),
        "l6c": ("A group that has paid everything is ticked ✓.", "The totals update with every payment."),
        "l7": ("Record your expenses: venue, DJ, caterer…",
               "The planned amount is used for the budget; the actual amount replaces it once known."),
        "l8": ("Follow the result at any time, and download everything to Excel.",
               "Planned result and result to date, live."),
    },
}
T = TEXTES[LANG]
OUT.mkdir(parents=True, exist_ok=True)
W, H = 1280, 720
plan = []

CSS = """
#guide-legende{position:fixed;left:0;right:0;bottom:0;z-index:99999;
  background:rgba(16,32,38,.94);color:#fff;padding:18px 40px 20px;
  font:500 24px/1.35 'IBM Plex Sans',sans-serif;display:flex;gap:18px;align-items:center;
  box-shadow:0 -6px 24px rgba(0,0,0,.25)}
#guide-legende .n{flex:none;background:#F2B33D;color:#10202A;border-radius:999px;
  font-weight:700;font-size:20px;padding:6px 16px}
#guide-legende small{display:block;font-size:18px;color:#C9D6DC;font-weight:400;margin-top:4px}
.guide-cible{outline:4px solid #F2B33D!important;outline-offset:6px!important;
  border-radius:10px;box-shadow:0 0 0 9999px rgba(10,20,25,.28)!important;position:relative;z-index:5}
.assistant-bouton,#assistant-bouton,.fab{display:none!important}
"""


def legende(page, num, cle, cible=None, sel_scroll=None):
    titre, detail = T[cle]
    page.evaluate("""([css, num, titre, detail, cible, scroll, DATE_VIDE]) => {
      document.querySelectorAll('#guide-legende,#guide-css').forEach(e => e.remove());
      // Dates au format jj/mm/aaaa : le navigateur de tournage
      // afficherait mm/jj/aaaa. Purement visuel.
      document.querySelectorAll('input[type=date]').forEach(i => {
        const v = i.value; i.type = 'text';
        if (v) { const [y, m, d] = v.split('-'); i.value = d + '/' + m + '/' + y; }
        else i.placeholder = DATE_VIDE;
      });
      document.querySelectorAll('.guide-cible').forEach(e => e.classList.remove('guide-cible'));
      const st = document.createElement('style'); st.id = 'guide-css'; st.textContent = css;
      document.head.appendChild(st);
      const d = document.createElement('div'); d.id = 'guide-legende';
      d.innerHTML = (num ? '<span class="n">' + num + '</span>' : '') +
        '<div>' + titre + (detail ? '<small>' + detail + '</small>' : '') + '</div>';
      document.body.appendChild(d);
      const c = cible ? document.querySelector(cible) : null;
      if (c) c.classList.add('guide-cible');
      const s = scroll ? document.querySelector(scroll) : c;
      if (s) {
        const r = s.getBoundingClientRect();
        const libre = window.innerHeight - d.offsetHeight;
        window.scrollBy(0, r.top - Math.max(90, (libre - r.height) / 2));
      }
    }""", [CSS, num, titre, detail, cible, sel_scroll, T["date_vide"]])
    page.wait_for_timeout(250)


def photo(page, duree):
    nom = f"{len(plan):02d}.jpg"
    page.screenshot(path=str(OUT / nom), type="jpeg", quality=92)
    plan.append({"image": nom, "duree": duree})


def carte(page, titre, sous_titre, duree):
    page.set_content(f"""<html><body style="margin:0;width:{W}px;height:{H}px;display:flex;
      flex-direction:column;justify-content:center;padding:0 110px;box-sizing:border-box;
      background:#12282C;color:#fff;font-family:'IBM Plex Sans',sans-serif">
      <div style="color:#F2B33D;font:700 18px monospace;letter-spacing:.2em">TASKFLOW &middot; GUIDE</div>
      <h1 style="font:700 64px/1.1 'Bricolage Grotesque',sans-serif;margin:18px 0 20px">{titre}</h1>
      <p style="font-size:26px;line-height:1.45;color:#C9D6DC;margin:0;max-width:900px">{sous_titre}</p>
    </body></html>""")
    photo(page, duree)


def connexion(ctx, email):
    page = ctx.new_page()
    page.goto(f"{BASE}/login")
    page.fill("input[name=email]", email)
    page.fill("input[name=password]", "motdepasse1")
    page.click("form[action='/login'] button[type=submit]")
    page.wait_for_load_state()
    # Bouton FR/EN de l'app : le choix est enregistre sur le compte.
    page.click(f"button[name=lang][value={LANG}]")
    page.wait_for_load_state()
    return page


with sync_playwright() as p:
    nav = p.chromium.launch(args=["--lang=fr-FR" if LANG == "fr" else "--lang=en-GB"])
    ctx_t = nav.new_context(viewport={"width": W, "height": H}, locale="fr-FR" if LANG == "fr" else "en-GB")
    ctx_s = nav.new_context(viewport={"width": W, "height": H}, locale="fr-FR" if LANG == "fr" else "en-GB")
    t = connexion(ctx_t, "thomas@exemple.com")
    s = connexion(ctx_s, "sarah@exemple.com")

    # --- titre
    carte(t, *T["titre"], 5)
    G = T["groupes"]

    # --- 1. creer le projet
    t.goto(f"{BASE}/projets")
    t.select_option("#p-modele", "fete")
    t.fill("#p-nom", T["projet"])
    legende(t, "1", "l1", "form[action='/projets/nouveau']")
    photo(t, 6)
    t.click("form[action='/projets/nouveau'] button[type=submit]")
    t.wait_for_load_state()
    pid = re.search(r"/projets/(\d+)", t.url).group(1)

    # --- 2. inviter un organisateur par son User ID
    s.goto(f"{BASE}/projets")
    legende(s, "2", "l2a", ".user-id")
    photo(s, 6)
    t.fill("form[action$='/inviter'] input[name=code]", "Sarah4821")
    legende(t, "2", "l2b", "form[action$='/inviter']")
    photo(t, 6)
    t.click("form[action$='/inviter'] button[type=submit]")
    t.wait_for_load_state()
    s.goto(f"{BASE}/projets")
    s.fill(".projet-invitation input[name=display_name]", T["sarah"])
    s.click(".projet-invitation form[action$='/accepter'] button[type=submit]")
    s.wait_for_load_state()

    # --- 3. budget
    t.goto(f"{BASE}/projets/{pid}")
    legende(t, "3", "l3", ".page-actions a[href$='/budget']")
    photo(t, 5)

    # --- 4. tarifs
    t.goto(f"{BASE}/projets/{pid}/budget")
    form_tarif = "form.tarif-form[action$='/budget/tarifs']"
    for k, (nom, prix) in enumerate(zip(T["tarifs"], ("1000", "500"))):
        t.fill(f"{form_tarif} input[name=name]", nom)
        t.fill(f"{form_tarif} input[name=prix]", prix)
        if k == 0:
            legende(t, "4", "l4a", "#tarifs")
            photo(t, 6)
        t.click(f"{form_tarif} button[type=submit]")
        t.wait_for_load_state()
    legende(t, "4", "l4b", "#tarifs")
    photo(t, 4)

    # --- 5. groupes de participants
    def groupe(nom, resp, adultes, enfants, montrer=False):
        t.goto(f"{BASE}/projets/{pid}/budget#nouveau-groupe")
        t.fill("#g-nom", nom)
        t.select_option("#g-resp", label=resp)
        champs = t.locator("#nouveau-groupe .quantites input")
        champs.nth(0).fill(str(adultes))
        champs.nth(1).fill(str(enfants))
        if montrer:
            legende(t, "5", "l5a", "#nouveau-groupe")
            photo(t, 7)
        t.click("#nouveau-groupe button[type=submit]")
        t.wait_for_load_state()

    groupe(G[0], T["sarah"], 2, 3, montrer=True)
    groupe(G[1], "Thomas", 4, 0)
    groupe(G[2], "Thomas", 3, 1)

    t.goto(f"{BASE}/projets/{pid}/budget")
    legende(t, "5", "l5b", ".budget-table:not(.total)")
    photo(t, 6)

    # --- 6. argent recu
    t.click(f"text={G[1]}")
    t.wait_for_load_state()
    t.fill("#p-montant", "4000")
    t.fill("#p-moyen", T["moyens"][0])
    legende(t, "6", "l6a", "form[action$='/paiements']")
    photo(t, 7)
    t.click("form[action$='/paiements'] button[type=submit]")
    t.wait_for_load_state()

    t.goto(f"{BASE}/projets/{pid}/budget")
    t.click(f"text={G[0]}")
    t.wait_for_load_state()
    t.fill("#p-montant", "1500")
    t.fill("#p-moyen", T["moyens"][1])
    t.click("form[action$='/paiements'] button[type=submit]")
    t.wait_for_load_state()
    legende(t, "6", "l6b", ".stats")
    photo(t, 6)

    t.goto(f"{BASE}/projets/{pid}/budget")
    legende(t, "6", "l6c", ".budget-table:not(.total)")
    photo(t, 6)

    # --- 7. depenses
    t.goto(f"{BASE}/projets/{pid}/budget#depenses")
    t.fill("#depenses input[name=libelle]", T["depense"][0])
    t.fill("#depenses form[action$='/budget/depenses'] input[name=categorie]", T["depense"][1])
    t.fill("#depenses form[action$='/budget/depenses'] input[name=prevu]", "6000")
    legende(t, "7", "l7", "#depenses")
    photo(t, 6)
    t.click("#depenses form[action$='/budget/depenses'] button[type=submit]")
    t.wait_for_load_state()

    # --- 8. resultat et export
    t.goto(f"{BASE}/projets/{pid}/budget")
    legende(t, "8", "l8", ".page-actions a[href$='export.xlsx']", ".stats")
    photo(t, 7)

    carte(t, *T["fin"], 5)
    nav.close()

(OUT / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
print(len(plan), "plans,", sum(x["duree"] for x in plan), "s")
