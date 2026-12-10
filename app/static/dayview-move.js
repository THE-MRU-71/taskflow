/* Vue jour (3.7.1) : changer l'heure d'une tache en la faisant glisser.
 *
 * Dans la grille horaire, un bloc de tache est la fenetre qui FINIT a son
 * echeance (voir app/dayview.py). On l'attrape (souris : clic puis on bouge ;
 * telephone : appui long de 0,4 s) et on la monte ou la descend : le bloc
 * suit, aimante au quart d'heure, et affiche la nouvelle fenetre. Au lacher,
 * l'echeance devient la fin du bloc. Le jour ne change pas ici : pour ca,
 * le glisser-deposer du Calendrier (static/move.js).
 *
 * Le depot envoie le formulaire cache <form data-dv-move-form> vers
 * /tasks/<id>/move avec to_date et to_time : un vrai POST avec son jeton
 * CSRF, puis la page se recharge avec le message. Le serveur refait tous les
 * controles (tache a soi, non terminee, heure pas deja passee).
 *
 * Marquage (calendar_day.html) :
 *   grille : data-dv-grid data-dv-debut (heure) data-dv-fin (heure) data-dv-pxh
 *   bloc   : data-dv-task="<id>" data-dv-duree (min) data-dv-echeance (min)
 */
(function () {
  'use strict';
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }

  var form = document.querySelector('form[data-dv-move-form]');
  var grille = document.querySelector('[data-dv-grid]');
  if (!form || !grille || !window.PointerEvent) return;

  var PAS = 15;           // minutes : on s'aimante au quart d'heure
  var APPUI_MS = 400;
  var SEUIL_SOURIS = 6;
  var SEUIL_DOIGT = 10;
  var BORD = 70;
  var MIN_VISIBLE = 20;   // comme DUREE_MIN_VISIBLE dans dayview.py

  var hDebut = parseInt(grille.dataset.dvDebut, 10);
  var hFin = parseInt(grille.dataset.dvFin, 10);
  var pxh = parseFloat(grille.dataset.dvPxh);

  var etat = null;
  var bloquerClic = false;

  function hm(m) {
    m = Math.max(0, Math.min(m, 24 * 60 - 1));
    var h = Math.floor(m / 60), mn = m % 60;
    return (h < 10 ? '0' : '') + h + ':' + (mn < 10 ? '0' : '') + mn;
  }
  function px(minutes) { return (minutes - hDebut * 60) * pxh / 60; }
  function yGrille(clientY) { return clientY - grille.getBoundingClientRect().top; }

  function finPour(clientY) {
    var dMin = (yGrille(clientY) - etat.p0) * 60 / pxh;
    var fin = Math.round((etat.fin0 + dMin) / PAS) * PAS;
    var mini = hDebut * 60 + PAS;
    var maxi = Math.min(hFin * 60, 24 * 60 - 1);
    fin = Math.max(mini, Math.min(fin, maxi));
    if (fin >= 24 * 60) fin = 24 * 60 - 1;   // 23:59, pas minuit du lendemain
    return fin;
  }

  function dessiner() {
    var fin = etat.fin;
    var debut = Math.max(fin - etat.duree, hDebut * 60);
    etat.el.style.top = px(debut).toFixed(1) + 'px';
    etat.el.style.height = (Math.max(fin - debut, MIN_VISIBLE) * pxh / 60).toFixed(1) + 'px';
    etat.etiquette.textContent = hm(fin - etat.duree) + ' – ' + hm(fin) + ' · ' +
      T('echeance {0}').replace('{0}', hm(fin));
    etat.el.classList.toggle('dv-inchange', fin === etat.fin0);
  }

  function boucle() {
    if (!etat || !etat.actif) return;
    var v = 0;
    if (etat.y < BORD) v = -Math.ceil((BORD - etat.y) / 5);
    else if (etat.y > window.innerHeight - BORD) v = Math.ceil((etat.y - window.innerHeight + BORD) / 5);
    if (v) {
      window.scrollBy(0, v);
      etat.fin = finPour(etat.y);
      dessiner();
    }
    etat.raf = window.requestAnimationFrame(boucle);
  }

  function demarrer() {
    etat.actif = true;
    document.documentElement.classList.add('tf-glisse');
    etat.el.classList.add('dv-glisse');
    etat.style0 = { top: etat.el.style.top, height: etat.el.style.height };
    etat.etiquette = document.createElement('span');
    etat.etiquette.className = 'dv-etiquette';
    etat.el.appendChild(etat.etiquette);
    etat.fin = etat.fin0;
    dessiner();
    if (etat.type !== 'mouse' && navigator.vibrate) navigator.vibrate(12);
    etat.raf = window.requestAnimationFrame(boucle);
  }

  function nettoyer(annuler) {
    if (!etat) return;
    clearTimeout(etat.timer);
    if (etat.raf) window.cancelAnimationFrame(etat.raf);
    if (etat.actif) {
      document.documentElement.classList.remove('tf-glisse');
      if (annuler) {
        etat.el.classList.remove('dv-glisse', 'dv-inchange');
        etat.el.style.top = etat.style0.top;
        etat.el.style.height = etat.style0.height;
        if (etat.etiquette) etat.etiquette.remove();
      }
      // Le relachement est suivi d'un clic sur le lien : pas d'ouverture.
      bloquerClic = true;
      setTimeout(function () { bloquerClic = false; }, 0);
    }
    etat = null;
  }

  function lacher() {
    if (etat.fin === etat.fin0) { nettoyer(true); return; }
    form.action = '/tasks/' + encodeURIComponent(etat.id) + '/move';
    form.elements.to_time.value = hm(etat.fin);
    etat.el.classList.add('dv-envoi');
    nettoyer(false);
    form.submit();
  }

  document.addEventListener('pointerdown', function (e) {
    if (etat || e.button !== 0 || !e.isPrimary) return;
    var el = e.target.closest('[data-dv-task]');
    if (!el) return;
    etat = {
      el: el,
      id: el.dataset.dvTask,
      duree: parseInt(el.dataset.dvDuree, 10) || 30,
      fin0: parseInt(el.dataset.dvEcheance, 10),
      type: e.pointerType,
      x0: e.clientX, y0: e.clientY, y: e.clientY,
      p0: yGrille(e.clientY),
      actif: false, timer: null, raf: null
    };
    if (e.pointerType !== 'mouse') {
      etat.timer = setTimeout(function () { if (etat && !etat.actif) demarrer(); }, APPUI_MS);
    }
  });

  document.addEventListener('pointermove', function (e) {
    if (!etat) return;
    etat.y = e.clientY;
    if (!etat.actif) {
      var d = Math.abs(e.clientX - etat.x0) + Math.abs(e.clientY - etat.y0);
      if (etat.type === 'mouse') { if (d > SEUIL_SOURIS) demarrer(); }
      else if (d > SEUIL_DOIGT) nettoyer(true); // le doigt fait defiler la page
      if (!etat || !etat.actif) return;
    }
    etat.fin = finPour(etat.y);
    dessiner();
  });

  document.addEventListener('pointerup', function () {
    if (!etat) return;
    if (etat.actif) lacher(); else nettoyer(true);
  });
  document.addEventListener('pointercancel', function () { nettoyer(true); });

  document.addEventListener('touchmove', function (e) {
    if (etat && etat.actif) e.preventDefault();
  }, { passive: false });
  document.addEventListener('contextmenu', function (e) {
    if (etat || e.target.closest('[data-dv-task]')) e.preventDefault();
  });
  document.addEventListener('dragstart', function (e) {
    if (e.target.closest && e.target.closest('[data-dv-task]')) e.preventDefault();
  });
  document.addEventListener('click', function (e) {
    if (bloquerClic) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && etat && etat.actif) nettoyer(true);
  });
})();
