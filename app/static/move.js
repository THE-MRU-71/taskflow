/* Glisser-deposer des taches (3.6) : Calendrier et « jour par jour » du
 * Planning.
 *
 * On attrape une tache (souris : on clique et on bouge ; telephone : appui
 * long de 0,4 s), on la lache sur un autre jour : l'echeance passe a ce jour,
 * a la meme heure. Rien d'autre ne change.
 *
 * Le depot envoie le formulaire cache <form data-move-form> (_move_form.html)
 * vers /tasks/<id>/move : un vrai POST avec son jeton CSRF, puis la page se
 * recharge avec le message. Le serveur refait tous les controles (tache a
 * soi, non terminee, jour pas passe) : ce script ne decide de rien.
 *
 * Marquage dans les gabarits :
 *   data-move-task="<id>" data-move-from="<AAAA-MM-JJ>"   ce qu'on attrape
 *   data-drop-date="<AAAA-MM-JJ>" data-drop-label="..."    ou on peut lacher
 *
 * Fait a la main avec les Pointer Events plutot qu'avec le glisser-deposer
 * natif du HTML : ce dernier ne marche pas au doigt sur iPhone, et il
 * suivrait le lien de la tache au moindre faux mouvement.
 */
(function () {
  'use strict';
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }

  var form = document.querySelector('form[data-move-form]');
  if (!form || !window.PointerEvent) return;

  var APPUI_MS = 400;   // appui long au doigt avant de pouvoir glisser
  var SEUIL_SOURIS = 6; // pixels avant qu'un clic devienne un glisser
  var SEUIL_DOIGT = 10; // le doigt bouge avant l'appui long : c'est un defilement
  var BORD = 70;        // zone en haut et en bas de l'ecran qui fait defiler

  var etat = null;
  var bloquerClic = false;

  function racine() { return document.documentElement; }

  function cibleSous(x, y) {
    var el = document.elementFromPoint(x, y);
    return el ? el.closest('[data-drop-date]') : null;
  }

  function poserCible(c) {
    if (c && c.dataset.dropDate === etat.depart) c = null;
    if (c === etat.cible) return;
    if (etat.cible) etat.cible.classList.remove('tf-cible');
    etat.cible = c;
    if (c) c.classList.add('tf-cible');
    etat.ligne.textContent = c
      ? T('Lacher sur : {0}').replace('{0}', c.dataset.dropLabel || c.dataset.dropDate)
      : T("Choisis un autre jour");
  }

  function placerFantome() {
    var dy = etat.type === 'mouse' ? 14 : -64; // au doigt : au-dessus, pas dessous
    etat.fantome.style.transform =
      'translate(' + Math.round(etat.x + 14) + 'px,' + Math.round(etat.y + dy) + 'px)';
  }

  function boucle() {
    if (!etat || !etat.actif) return;
    var v = 0;
    if (etat.y < BORD) v = -Math.ceil((BORD - etat.y) / 5);
    else if (etat.y > window.innerHeight - BORD) v = Math.ceil((etat.y - window.innerHeight + BORD) / 5);
    if (v) {
      window.scrollBy(0, v);
      poserCible(cibleSous(etat.x, etat.y));
    }
    etat.raf = window.requestAnimationFrame(boucle);
  }

  function demarrer() {
    etat.actif = true;
    racine().classList.add('tf-glisse');
    etat.el.classList.add('tf-source');

    var f = document.createElement('div');
    f.className = 'tf-fantome';
    f.setAttribute('aria-hidden', 'true');
    var titre = document.createElement('strong');
    titre.textContent = etat.titre;
    etat.ligne = document.createElement('small');
    f.appendChild(titre);
    f.appendChild(etat.ligne);
    document.body.appendChild(f);
    etat.fantome = f;

    placerFantome();
    poserCible(cibleSous(etat.x, etat.y));
    if (etat.type !== 'mouse' && navigator.vibrate) navigator.vibrate(12);
    etat.raf = window.requestAnimationFrame(boucle);
  }

  function nettoyer() {
    if (!etat) return;
    clearTimeout(etat.timer);
    if (etat.raf) window.cancelAnimationFrame(etat.raf);
    if (etat.actif) {
      racine().classList.remove('tf-glisse');
      etat.el.classList.remove('tf-source');
      if (etat.cible) etat.cible.classList.remove('tf-cible');
      if (etat.fantome) etat.fantome.remove();
      // Le relachement est suivi d'un clic sur le lien de la tache : il ne
      // doit pas ouvrir sa fiche.
      bloquerClic = true;
      setTimeout(function () { bloquerClic = false; }, 0);
    }
    etat = null;
  }

  function lacher() {
    var c = etat.cible;
    if (!c) { nettoyer(); return; }
    form.action = '/tasks/' + encodeURIComponent(etat.id) + '/move';
    form.elements.to_date.value = c.dataset.dropDate;
    c.classList.add('tf-envoi');
    etat.cible = null; // garder le surlignage pendant l'envoi
    nettoyer();
    form.submit();
  }

  document.addEventListener('pointerdown', function (e) {
    if (etat || e.button !== 0 || !e.isPrimary) return;
    var el = e.target.closest('[data-move-task]');
    if (!el) return;
    etat = {
      el: el,
      id: el.dataset.moveTask,
      depart: el.dataset.moveFrom,
      titre: (el.dataset.moveTitle || el.textContent).trim(),
      type: e.pointerType,
      x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY,
      actif: false, cible: null, timer: null, raf: null
    };
    if (e.pointerType !== 'mouse') {
      etat.timer = setTimeout(function () { if (etat && !etat.actif) demarrer(); }, APPUI_MS);
    }
  });

  document.addEventListener('pointermove', function (e) {
    if (!etat) return;
    etat.x = e.clientX; etat.y = e.clientY;
    if (!etat.actif) {
      var d = Math.abs(etat.x - etat.x0) + Math.abs(etat.y - etat.y0);
      if (etat.type === 'mouse') { if (d > SEUIL_SOURIS) demarrer(); }
      else if (d > SEUIL_DOIGT) nettoyer(); // le doigt fait defiler la page
      return;
    }
    placerFantome();
    poserCible(cibleSous(etat.x, etat.y));
  });

  document.addEventListener('pointerup', function () {
    if (!etat) return;
    if (etat.actif) lacher(); else nettoyer();
  });
  document.addEventListener('pointercancel', nettoyer);

  // Pendant un glisser au doigt, le navigateur ne doit pas faire defiler la
  // page : c'est nous qui le faisons quand on approche du bord.
  document.addEventListener('touchmove', function (e) {
    if (etat && etat.actif) e.preventDefault();
  }, { passive: false });

  // Appui long : pas de menu du lien (Android) ni de glisser natif (souris).
  document.addEventListener('contextmenu', function (e) {
    if (etat || e.target.closest('[data-move-task]')) e.preventDefault();
  });
  document.addEventListener('dragstart', function (e) {
    if (e.target.closest && e.target.closest('[data-move-task]')) e.preventDefault();
  });

  document.addEventListener('click', function (e) {
    if (bloquerClic) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && etat && etat.actif) nettoyer();
  });
})();
