/* Assistant IA (3.4, essai administrateur).
 *
 * La reponse du modele est du texte qu'on ne controle pas : elle est
 * inseree avec textContent / createElement, jamais avec innerHTML. Seuls
 * les listes (« - », « 1. ») et le gras (**...**) sont mis en forme.
 *
 * Le fil de la conversation vit dans cette page (variable `fil`) et dans
 * sessionStorage, qui s'efface a la fermeture de l'onglet : rien n'est
 * enregistre sur le serveur.
 */
(function () {
  "use strict";
  var panneau = document.getElementById("assistant");
  var bouton = document.getElementById("assistant-ouvrir");
  if (!panneau || !bouton) return;

  var zone = document.getElementById("assistant-fil");
  var form = document.getElementById("assistant-form");
  var champ = document.getElementById("assistant-question");
  var CLE = "tf-assistant";
  var accueil = zone.innerHTML;
  var fil = [];
  var occupe = false;

  try { fil = JSON.parse(sessionStorage.getItem(CLE) || "[]"); } catch (e) { fil = []; }
  if (!Array.isArray(fil)) fil = [];

  function sauver() {
    try { sessionStorage.setItem(CLE, JSON.stringify(fil.slice(-20))); } catch (e) { /* stockage indisponible */ }
  }

  // **gras** -> <strong>, le reste en texte
  function enLigne(parent, texte) {
    var morceaux = texte.split(/\*\*/);
    morceaux.forEach(function (m, i) {
      if (!m) return;
      if (i % 2 === 1) {
        var s = document.createElement("strong");
        s.textContent = m;
        parent.appendChild(s);
      } else {
        parent.appendChild(document.createTextNode(m));
      }
    });
  }

  function rendu(texte) {
    var bloc = document.createDocumentFragment();
    var liste = null;
    texte.split(/\r?\n/).forEach(function (ligne) {
      var l = ligne.trim();
      var puce = l.match(/^[-*•]\s+(.*)$/);
      var num = l.match(/^\d+[.)]\s+(.*)$/);
      if (puce || num) {
        var type = num ? "OL" : "UL";
        if (!liste || liste.tagName !== type) {
          liste = document.createElement(type.toLowerCase());
          bloc.appendChild(liste);
        }
        var li = document.createElement("li");
        enLigne(li, (puce || num)[1]);
        liste.appendChild(li);
        return;
      }
      liste = null;
      if (!l) return;
      var titre = l.match(/^#{1,4}\s+(.*)$/);
      var p = document.createElement("p");
      if (titre) {
        var s = document.createElement("strong");
        s.textContent = titre[1];
        p.appendChild(s);
      } else {
        enLigne(p, l);
      }
      bloc.appendChild(p);
    });
    return bloc;
  }

  function ajouter(role, texte, classe) {
    var div = document.createElement("div");
    div.className = "assistant-msg " + (role === "user" ? "assistant-moi" : "assistant-ia") + (classe ? " " + classe : "");
    if (role === "user") {
      div.textContent = texte;
    } else {
      div.appendChild(rendu(texte));
    }
    zone.appendChild(div);
    zone.scrollTop = zone.scrollHeight;
    return div;
  }

  function afficherFil() {
    zone.innerHTML = accueil;   // texte du gabarit, deja echappe par Jinja
    fil.forEach(function (m) { ajouter(m.role, m.content); });
  }

  function ouvrir(oui) {
    panneau.classList.toggle("hidden", !oui);
    bouton.setAttribute("aria-expanded", oui ? "true" : "false");
    if (oui) { champ.focus(); zone.scrollTop = zone.scrollHeight; }
  }

  bouton.addEventListener("click", function () { ouvrir(panneau.classList.contains("hidden")); });
  document.getElementById("assistant-fermer").addEventListener("click", function () { ouvrir(false); });
  document.getElementById("assistant-vider").addEventListener("click", function () {
    fil = []; sauver(); afficherFil(); champ.focus();
  });
  panneau.addEventListener("keydown", function (e) {
    if (e.key === "Escape") ouvrir(false);
  });
  // Entree envoie, Maj+Entree passe a la ligne. Les raccourcis clavier de
  // ui.js sont deja inactifs pendant une saisie dans un champ.
  champ.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var question = champ.value.trim();
    if (!question || occupe) return;
    occupe = true;
    var historique = fil.slice(-6);
    fil.push({ role: "user", content: question });
    ajouter("user", question);
    champ.value = "";
    var attente = ajouter("assistant", panneau.dataset.attente, "assistant-attente");

    fetch("/admin/assistant", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": panneau.dataset.csrf },
      body: JSON.stringify({ question: question, history: historique })
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; });
      })
      .then(function (d) {
        attente.remove();
        if (d && typeof d.answer === "string") {
          fil.push({ role: "assistant", content: d.answer });
          ajouter("assistant", d.answer);
        } else {
          // La question ratee sort du fil : elle ne doit pas etre renvoyee
          // comme contexte a la prochaine.
          fil.pop();
          ajouter("assistant", (d && d.error) || panneau.dataset.erreur, "assistant-erreur");
        }
        sauver();
      })
      .catch(function () {
        attente.remove();
        fil.pop();
        ajouter("assistant", panneau.dataset.erreur, "assistant-erreur");
      })
      .then(function () { occupe = false; champ.focus(); });
  });

  afficherFil();
})();
