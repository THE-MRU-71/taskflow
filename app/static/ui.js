/* Comportements communs, declares en attributs data-* dans les gabarits.
 *
 * Ils remplacent les anciens onclick="..." / onsubmit="..." ecrits dans le
 * HTML. La politique CSP (app/security.py) interdit desormais ces attributs :
 * c'est ce qui empeche un script injecte de s'executer. Tout comportement
 * doit donc passer par ce fichier ou par un <script nonce="...">.
 *
 * Bonus de securite : un message de confirmation contenant un nom saisi par
 * l'utilisateur (categorie, champ, etape) n'est plus du code JavaScript. Avec
 * l'ancien onsubmit="return confirm('... {{ nom }} ...')", une apostrophe
 * dans le nom -- que le navigateur decode avant d'executer -- permettait de
 * sortir de la chaine et d'ecrire du code.
 *
 * Tout est delegue au document : les elements remplaces par live.js lors du
 * rafraichissement automatique gardent leur comportement sans rien refaire.
 *
 *   <form data-confirm="Supprimer ?">       confirmation avant envoi
 *   <button data-confirm="Supprimer ?">     confirmation avant le clic
 *   <input data-select-on-click>            selectionne tout au clic
 *   <select data-autosubmit>                envoie le formulaire au changement
 *   <button data-tour-start>                lance la visite guidee
 *   <td data-day-href="/calendar/day/...">  un clic dans la case (hors lien,
 *                                          bouton ou formulaire) ouvre la vue jour
 */
(function () {
  'use strict';
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }

  // 3.6.1 : case du Calendrier -> vue jour. Les liens de la case (taches,
  // activites, « + ») gardent leur propre destination. Un glisser-deposer
  // termine n'arrive pas jusqu'ici : move.js arrete le clic qui le suit.
  document.addEventListener('click', function (e) {
    var cell = e.target.closest && e.target.closest('[data-day-href]');
    if (!cell || e.defaultPrevented) return;
    if (e.target.closest('a, button, form, input, select, textarea')) return;
    if (window.getSelection && String(window.getSelection())) return;
    window.location.href = cell.dataset.dayHref;
  });

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form.dataset && form.dataset.confirm !== undefined) {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    }
  }, true);

  document.addEventListener('click', function (e) {
    var el = e.target.closest && e.target.closest('[data-confirm], [data-select-on-click], [data-tour-start]');
    if (!el || el.tagName === 'FORM') return;

    if (el.dataset.confirm !== undefined) {
      if (!window.confirm(el.dataset.confirm)) e.preventDefault();
      return;
    }
    if (el.dataset.selectOnClick !== undefined && el.select) {
      el.select();
      return;
    }
    if (el.dataset.tourStart !== undefined && typeof window.tfTourDemarrer === 'function') {
      window.tfTourDemarrer();
    }
  });

  document.addEventListener('change', function (e) {
    var el = e.target;
    if (el.dataset && el.dataset.autosubmit !== undefined && el.form) {
      // form.submit() et non requestSubmit() : c'est ce que faisait l'ancien
      // onchange, et il ne declenche pas les confirmations du formulaire.
      el.form.submit();
    }
  });

  /* ---------------------------------------------- application installable
     Le service worker (/sw.js) rend Taskflow installable sur telephone et
     ordinateur. Il ne garde aucune page, seulement les fichiers statiques :
     voir sw.js. Un echec d'enregistrement (HTTP simple, navigateur ancien)
     n'empeche rien : le site fonctionne comme avant. */
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').catch(function () {});
    });
  }

  /* Bouton « Installer » : Chrome et Edge proposent l'installation via
     l'evenement beforeinstallprompt. On le garde pour le declencher au clic,
     et on ne montre le bouton que s'il est utilisable. Safari (iPhone) n'a
     pas cet evenement : la page affiche alors la marche a suivre. */
  var invite = null;
  var installee = window.matchMedia && window.matchMedia('(display-mode: standalone)').matches;
  function montrer(sel, oui) {
    document.querySelectorAll(sel).forEach(function (el) { el.hidden = !oui; });
  }
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    invite = e;
    montrer('[data-install-button]', true);
    montrer('[data-install-manual]', false);
  });
  window.addEventListener('appinstalled', function () {
    invite = null;
    montrer('[data-install-button]', false);
    montrer('[data-install-done]', true);
    montrer('[data-install-tip]', false);
  });
  document.addEventListener('DOMContentLoaded', function () {
    if (installee) {
      montrer('[data-install-done]', true);
      montrer('[data-install-manual]', false);
    }
  });
  /* Invitation du tableau de bord (2.8.1), telephone seulement. */
  var CLE_ASTUCE = 'tf-install-tip';
  var DELAI_ASTUCE = 30 * 24 * 3600 * 1000;
  function astuceRepoussee() {
    try {
      var t = parseInt(window.localStorage.getItem(CLE_ASTUCE) || '0', 10);
      return t && (Date.now() - t) < DELAI_ASTUCE;
    } catch (err) { return false; }
  }
  document.addEventListener('DOMContentLoaded', function () {
    var astuce = document.querySelector('[data-install-tip]');
    if (!astuce || installee || astuceRepoussee()) return;
    if (!(window.matchMedia && window.matchMedia('(max-width: 700px)').matches)) return;
    var ios = /iPhone|iPad|iPod/.test(navigator.userAgent) && !window.MSStream;
    montrer('[data-install-ios]', ios);
    if (!ios && !invite) montrer('[data-install-other]', true);
    astuce.hidden = false;
  });
  document.addEventListener('click', function (e) {
    var fermer = e.target.closest && e.target.closest('[data-install-tip-close]');
    if (!fermer) return;
    try { window.localStorage.setItem(CLE_ASTUCE, String(Date.now())); } catch (err) { /* sans stockage : juste cache */ }
    montrer('[data-install-tip]', false);
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-install-button]');
    if (!b || !invite) return;
    invite.prompt();
    invite.userChoice.finally(function () { invite = null; montrer('[data-install-button]', false); });
  });

  /* ---------------------------------------------------- raccourcis clavier
     Actifs uniquement pour un compte connecte (<body data-shortcuts>), et
     jamais pendant une saisie : taper « n » dans une note ne doit pas ouvrir
     une nouvelle tache. Les touches avec Ctrl, Alt ou Cmd sont laissees au
     navigateur. */
  var RACCOURCIS = {
    n: function () { window.location.href = '/tasks/new'; },
    t: function () { window.location.href = '/'; },
    l: function () { window.location.href = '/tasks'; },
    c: function () { window.location.href = '/calendar'; },
    '/': function () {
      var champ = document.querySelector('.topsearch input');
      if (champ) { champ.focus(); champ.select(); }
    },
    '?': function () {
      var d = document.getElementById('shortcuts-help');
      if (d && d.showModal && !d.open) d.showModal();
    }
  };
  function enSaisie(el) {
    if (!el) return false;
    var tag = el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
  }
  document.addEventListener('keydown', function (e) {
    if (!document.body || document.body.dataset.shortcuts === undefined) return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    if (enSaisie(e.target)) return;
    if (document.querySelector('dialog[open]') && e.key !== 'Escape') return;
    if (document.getElementById('tour-voile')) return;   // visite guidee en cours
    var action = RACCOURCIS[e.key];
    if (!action) return;
    e.preventDefault();
    action();
  });

  /* ---------------------------------------------------------- ajout rapide
     Apercu en direct de ce que le serveur comprend (/api/quickadd). Le
     texte est construit avec textContent, jamais innerHTML : il contient ce
     que la personne tape. */
  var minuteur = null;
  var aideInitiale = null;
  document.addEventListener('input', function (e) {
    var champ = e.target;
    if (!champ.matches || !champ.matches('[data-quickadd]')) return;
    var form = champ.closest('form');
    var apercu = form && form.querySelector('[data-quickadd-preview]');
    if (!apercu) return;
    if (aideInitiale === null) aideInitiale = apercu.cloneNode(true);
    clearTimeout(minuteur);
    var texte = champ.value.trim();
    if (!texte) {
      apercu.replaceWith(aideInitiale.cloneNode(true));
      return;
    }
    minuteur = setTimeout(function () {
      fetch('/api/quickadd?text=' + encodeURIComponent(texte), { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d || champ.value.trim() !== texte) return;
          var cible = form.querySelector('[data-quickadd-preview]');
          cible.textContent = '';
          var titre = document.createElement('strong');
          titre.textContent = '→ ' + (d.title || T('(titre manquant)'));
          cible.appendChild(titre);
          var morceaux = d.recognized.slice();
          if (d.learned_minutes) morceaux.push(T('duree apprise') + ' ' + d.learned_minutes);
          if (!morceaux.length) morceaux.push(T('sans date ni duree'));
          cible.appendChild(document.createTextNode(' · ' + morceaux.join(' · ')));
        })
        .catch(function () {});
    }, 250);
  });
})();
