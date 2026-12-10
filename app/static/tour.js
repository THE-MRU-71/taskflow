/* Visite guidee.
 *
 * Elle traverse plusieurs pages, ce qui impose deux choix :
 *
 *   - la progression vit dans localStorage, pas en memoire. Chaque « Suivant »
 *     qui change de page recharge la fenetre, et tout etat en memoire
 *     disparaitrait avec elle ;
 *   - les etapes designent des elements par `data-tour`, pas par des classes
 *     CSS. Une classe change au premier remaniement visuel et la visite
 *     pointerait le vide sans que personne ne s'en apercoive.
 *
 * Une etape dont la cible est absente est sautee plutot que bloquante : mieux
 * vaut une visite incomplete qu'un visiteur coince derriere un voile noir.
 */
(function () {
  'use strict';

  // Textes dans la langue de la page : dictionnaire fourni par base.html
  // (window.TF_T, construit par i18n.textes_js). Repli sur le francais.
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }

  var CLE = 'tf_tour_etape';
  var CLE_FINIE = 'tf_tour_finie';
  /* Page visee par le dernier changement de page de la visite. Si on arrive
     ailleurs, le serveur a redirige (presentation pas refermee, session
     expiree...) : insister ferait recharger la fenetre en boucle, sans que
     personne puisse cliquer nulle part. La visite s'arrete alors. */
  var CLE_VERS = 'tf_tour_vers';

  var ETAPES = [
    { page: '/', cible: '[data-tour="chiffres"]',
      titre: T("Ton tableau de bord"),
      texte: T("Quatre chiffres pour situer la journee : ce qui a depasse son echeance, ce qui tombe aujourd'hui, la semaine qui vient, et ce que tu as deja termine.") },

    { page: '/', cible: '[data-tour="charge"]',
      titre: T("La charge des 7 jours"),
      texte: T("Chaque barre additionne les durees estimees du jour. Une barre qui depasse ta capacite est hachuree en rouge : la journee ne tiendra pas, et tu le vois avant de la vivre.") },

    { page: '/', cible: '[data-tour="nouvelle-tache"]',
      titre: T("Creons ta premiere tache"),
      texte: T("Ce bouton est accessible depuis n'importe quelle page. Clique sur Suivant, on y va ensemble.") },

    { page: '/tasks/new', cible: '[data-tour="tf-titre"]',
      titre: T("Un intitule clair"),
      texte: T("Ecris ce que tu dois faire, comme tu le dirais a voix haute. « Rappeler le garage » vaut mieux que « Garage ».") },

    { page: '/tasks/new', cible: '[data-tour="tf-categorie"]',
      titre: T("Une categorie"),
      texte: T("Elle sert a deux choses : retrouver tes taches, et surtout apprendre separement le temps que prend chaque type de travail. Tu peux en creer une a la volee dans le champ d'a cote.") },

    { page: '/tasks/new', cible: '[data-tour="tf-duree"]',
      titre: T("Le coeur de l'outil"),
      texte: T("Estime la duree, meme approximativement. Quand tu termineras la tache, tu saisiras le temps reellement passe. Des la deuxieme tache du meme genre, ce champ se remplira tout seul a partir de ton propre historique.") },

    { page: '/tasks/new', cible: '[data-tour="tf-rappels"]',
      titre: T("Les rappels"),
      texte: T("Par defaut la tache suit les reglages de ton compte. Pour une echeance sensible, tu peux lui donner son propre rythme sans toucher au reste.") },

    { page: '/activities', cible: '[data-tour="act-intro"]',
      titre: T("Ce qui n'est pas du travail"),
      texte: T("Sport, rendez-vous, cours : ces plages ne sont pas des taches. Elles <strong>retirent du temps disponible</strong> au lieu d'ajouter de la charge. Sans elles, l'outil croit que tu as six heures devant toi alors que tu en as quatre.") },

    { page: '/replan', cible: '[data-tour="plan-intro"]',
      titre: T("Quand la semaine coince"),
      texte: T("Cette page repere les journees en depassement et propose des decalages precis. Rien ne bouge sans que tu valides : l'outil conseille, il ne reorganise pas ton agenda dans ton dos.") },

    // 3.6.1 : le glisser-deposer (static/move.js), sur la meme page.
    { page: '/replan', cible: '[data-tour="plan-jours"]',
      titre: T("Ou deplace-la toi-meme"),
      texte: T("Attrape une tache et lache-la sur un autre jour : seule la date change, l'heure reste. Au telephone, appui long puis glisse. Ca marche aussi dans le Calendrier.") },

    { page: '/settings', cible: '[data-tour="set-mails"]',
      titre: T("Tu gardes la main"),
      texte: T("Rappels et recap du matin se coupent ici, independamment l'un de l'autre. Tu trouveras aussi sur cette page ta capacite par jour, tes jours travailles, tes categories et le flux pour ton agenda.") },

    { page: '/settings', cible: '[data-tour="recherche"]',
      titre: T("C'est tout"),
      texte: T("Ce champ cherche dans tes intitules, tes notes et tes types, taches terminees comprises. Bonne route : la presentation complete reste disponible dans les reglages.") }
  ];

  /* Transitions (3.8.2). Entre deux bulles de la meme page, le voile n'est
     plus detruit puis recree : la bulle s'efface, le projecteur glisse vers
     la nouvelle cible, puis la bulle reapparait a sa nouvelle place. Avant
     un changement de page, tout s'estompe ; a l'arrivee, tout se pose en
     douceur. « Reduire les animations » du systeme coupe tout cela. */
  var REDUIT = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var DUREE_SORTIE = REDUIT ? 0 : 170;
  var DUREE_GLISSE = REDUIT ? 0 : 420;

  function lireEtape() {
    var v = parseInt(localStorage.getItem(CLE) || '-1', 10);
    return isNaN(v) ? -1 : v;
  }

  function ecrireEtape(i) {
    try { localStorage.setItem(CLE, String(i)); } catch (e) { /* mode prive */ }
  }

  function oublierEcouteurs() {
    if (window.__tourResize) {
      window.removeEventListener('resize', window.__tourResize);
      window.removeEventListener('scroll', window.__tourResize);
      window.__tourResize = null;
    }
  }

  /* Estompe le voile puis le retire. Il garde son id pendant le fondu : le
     style en depend. Une visite relancee entre-temps le reconnait a la
     classe « sortie » et ne le reutilise pas. */
  function estomper(voile, ensuite) {
    voile.classList.add('sortie');
    voile.classList.remove('pret', 'change');
    setTimeout(function () {
      if (voile.parentNode) voile.remove();
      if (ensuite) ensuite();
    }, DUREE_SORTIE + 30);
  }

  /* versAccueil : bouton « Terminer » de la derniere bulle. La visite
     s'acheve dans les Reglages ; on revient au tableau de bord, la ou
     l'on travaille (3.8.3). « Passer » et la croix laissent ou l'on est. */
  function terminer(versAccueil) {
    try {
      localStorage.removeItem(CLE);
      localStorage.removeItem(CLE_VERS);
      localStorage.setItem(CLE_FINIE, '1');
    } catch (e) { /* mode prive */ }
    oublierEcouteurs();
    var voile = document.getElementById('tour-voile');
    var accueil = versAccueil === true && window.location.pathname !== '/';
    var partir = accueil ? function () { window.location.href = '/'; } : null;
    if (voile) { estomper(voile, partir); }
    else if (partir) { partir(); }
  }

  /* Index de la prochaine etape affichable sur la page courante, ou -1. */
  function etapeIci(depuis) {
    var chemin = window.location.pathname;
    for (var i = depuis; i < ETAPES.length; i++) {
      if (ETAPES[i].page !== chemin) return -1;
      if (document.querySelector(ETAPES[i].cible)) return i;
    }
    return -1;
  }

  function allerA(i) {
    ecrireEtape(i);
    if (i >= ETAPES.length) { terminer(true); return; }
    if (ETAPES[i].page !== window.location.pathname) {
      try { localStorage.setItem(CLE_VERS, ETAPES[i].page); } catch (e) { /* mode prive */ }
      var page = ETAPES[i].page;
      var voile = document.getElementById('tour-voile');
      oublierEcouteurs();
      if (voile) { estomper(voile, function () { window.location.href = page; }); }
      else { window.location.href = page; }
      return;
    }
    afficher(i);
  }

  function construire() {
    var voile = document.createElement('div');
    voile.id = 'tour-voile';
    voile.innerHTML =
      '<div class="tour-spot"></div>' +
      '<div class="tour-bulle" role="dialog" aria-modal="true" aria-labelledby="tour-titre">' +
        '<button class="tour-fermer" type="button" aria-label="' + T('Fermer la visite') + '">&times;</button>' +
        '<div class="tour-contenu" aria-live="polite">' +
          '<h2 id="tour-titre"></h2>' +
          '<p></p>' +
        '</div>' +
        '<div class="tour-pied">' +
          '<div class="tour-points"></div>' +
          '<div class="tour-actions">' +
            '<button class="tour-passer" type="button">' + T('Passer') + '</button>' +
            '<button class="tour-suivant" type="button"></button>' +
          '</div>' +
        '</div>' +
      '</div>';
    var points = voile.querySelector('.tour-points');
    for (var p = 0; p < ETAPES.length; p++) points.appendChild(document.createElement('span'));
    voile.querySelector('.tour-passer').onclick = terminer;
    voile.querySelector('.tour-fermer').onclick = terminer;
    document.body.appendChild(voile);
    return voile;
  }

  /* Textes, points d'avancement et bouton de l'etape i. */
  function remplir(voile, i) {
    var etape = ETAPES[i];
    voile.querySelector('h2').textContent = etape.titre;
    voile.querySelector('.tour-contenu p').innerHTML = etape.texte;
    var suivant = voile.querySelector('.tour-suivant');
    suivant.textContent = (i === ETAPES.length - 1) ? T('Terminer') : T('Suivant');
    suivant.disabled = false;
    /* Un double clic ne doit pas sauter une etape pendant la transition. */
    suivant.onclick = function () { suivant.disabled = true; allerA(i + 1); };
    var points = voile.querySelectorAll('.tour-points span');
    for (var p = 0; p < points.length; p++) {
      points[p].className = p === i ? 'on' : (p < i ? 'fait' : '');
    }
  }

  /* Ouvre l'onglet ou le bloc replie qui contient la cible, puis l'amene a
     l'ecran. */
  function preparer(cible) {
    /* La cible peut vivre dans une sous-section masquee -- les reglages sont
       en onglets. Un element cache mesure zero par zero : le projecteur se
       poserait dans le coin de l'ecran sur un element invisible. On ouvre
       donc son onglet avant toute mesure. */
    var panneau = cible.closest('[data-panel]');
    if (panneau && window.tfOngletOuvrir) {
      window.tfOngletOuvrir(panneau.dataset.panel);
    }
    /* Meme raison pour un bloc replie (« Plus d'options » du formulaire de
       tache, depuis la 2.7) : on le deplie avant de mesurer. */
    var replie = cible.closest('details');
    if (replie && !replie.open) replie.open = true;

    /* Defilement instantane, pas « smooth ». Les positions du projecteur et
       de la bulle se calculent par rapport a l'ecran : tant que la page
       glisse, elles sont fausses. C'est le projecteur qui glisse, lui, d'une
       cible a l'autre (classe « glisse »), une fois la page en place. */
    cible.scrollIntoView({ block: 'center', behavior: 'auto' });
    /* Au telephone, la bulle prend le bas de l'ecran : un element centre
       passait a moitie dessous (2.8.2). On le remonte juste sous la barre
       du haut. Sans effet sur un element fixe (bouton « + ») : placer()
       deplace alors la bulle. */
    if (window.innerWidth < 640) {
      var barre = document.querySelector('.topbar');
      var haut = barre ? Math.max(0, barre.getBoundingClientRect().bottom) : 0;
      window.scrollBy(0, cible.getBoundingClientRect().top - haut - 16);
    }
  }

  /* Petit anneau qui pulse une fois autour de la nouvelle cible. */
  function signaler(voile) {
    if (REDUIT) return;
    var spot = voile.querySelector('.tour-spot');
    spot.classList.remove('pulse');
    void spot.offsetWidth;
    spot.classList.add('pulse');
  }

  function suivre(voile, cible) {
    /* Un seul ecouteur, remplace a chaque etape. Sans ce menage, onze etapes
       laissaient onze ecouteurs actifs, tous pointant sur d'anciennes
       cibles. */
    oublierEcouteurs();
    window.__tourResize = function () { placer(voile, cible); };
    window.addEventListener('resize', window.__tourResize);
    window.addEventListener('scroll', window.__tourResize, { passive: true });
  }

  function afficher(i) {
    var cible = document.querySelector(ETAPES[i].cible);
    if (!cible) { allerA(i + 1); return; }

    var voile = document.getElementById('tour-voile');
    if (voile && voile.classList.contains('sortie')) { voile.remove(); voile = null; }

    if (voile && voile.classList.contains('pret')) {
      /* Meme page : on garde le voile. La bulle s'efface, puis le projecteur
         et la bulle glissent ensemble vers la nouvelle cible. Pendant le
         glissement seulement : en dehors, ils doivent suivre le defilement
         sans retard. */
      oublierEcouteurs();
      voile.classList.add('change');
      setTimeout(function () {
        if (!voile.parentNode) return;
        remplir(voile, i);
        preparer(cible);
        voile.classList.add('glisse');
        placer(voile, cible);
        voile.classList.remove('change');
        signaler(voile);
        suivre(voile, cible);
        setTimeout(function () { voile.classList.remove('glisse'); }, DUREE_GLISSE + 60);
      }, DUREE_SORTIE);
      return;
    }

    if (voile) voile.remove();
    voile = construire();
    remplir(voile, i);
    preparer(cible);
    /* Mesure apres le prochain rendu, quand la bulle a ses dimensions
       reelles : sans cela, offsetHeight vaut zero et le calcul deraille.
       Rien n'est visible avant (voir style.css) : pas de saut. */
    requestAnimationFrame(function () {
      placer(voile, cible);
      requestAnimationFrame(function () {
        voile.classList.add('pret');
        signaler(voile);
      });
    });
    suivre(voile, cible);
  }

  function placer(voile, cible) {
    var r = cible.getBoundingClientRect();
    var marge = 8;
    var spot = voile.querySelector('.tour-spot');
    spot.style.top = (r.top - marge) + 'px';
    spot.style.left = (r.left - marge) + 'px';
    spot.style.width = (r.width + marge * 2) + 'px';
    spot.style.height = (r.height + marge * 2) + 'px';

    var bulle = voile.querySelector('.tour-bulle');
    var h = bulle.offsetHeight;
    var etroit = window.innerWidth < 640;
    if (etroit) {
      /* Au telephone, la bulle occupe toute la largeur, en bas de l'ecran :
         la caler contre un element etroit la rendrait illisible. Mais si la
         cible est elle-meme en bas -- le bouton « + » flottant, au-dessus des
         onglets -- la bulle la recouvrirait : elle passe alors en haut.
         Elle reste en bas si la cible est si haute qu'elle toucherait la
         bulle des deux cotes. */
      bulle.style.top = ''; bulle.style.left = '';
      /* Hauteur de cible recouverte par la bulle, en bas puis en haut :
         on garde le cote qui en cache le moins (en bas a egalite). */
      var enBas = Math.max(0, (r.bottom + marge) - (window.innerHeight - 12 - h));
      var enHaut = Math.max(0, (12 + h) - (r.top - marge));
      bulle.classList.toggle('en-haut', enHaut < enBas);
      return;
    }
    var dessous = r.bottom + 14;
    if (dessous + h > window.innerHeight - 10) {
      dessous = Math.max(10, r.top - h - 14);
    }
    bulle.style.top = dessous + 'px';
    var gauche = r.left + r.width / 2 - bulle.offsetWidth / 2;
    gauche = Math.max(12, Math.min(gauche, window.innerWidth - bulle.offsetWidth - 12));
    bulle.style.left = gauche + 'px';
  }

  window.tfTourDemarrer = function () {
    try { localStorage.removeItem(CLE_FINIE); } catch (e) { /* mode prive */ }
    allerA(0);
  };

  document.addEventListener('DOMContentLoaded', function () {
    /* Lancement demande par la page d'accueil (?tour=1). Le parametre est
       retire de l'adresse aussitot : un rechargement ou un favori ne doit
       pas relancer la visite. */
    var params = new URLSearchParams(window.location.search);
    if (params.get('tour') === '1') {
      params.delete('tour');
      var reste = params.toString();
      history.replaceState(null, '', window.location.pathname + (reste ? '?' + reste : '') + window.location.hash);
      window.tfTourDemarrer();
      return;
    }

    var vers = null;
    try { vers = localStorage.getItem(CLE_VERS); localStorage.removeItem(CLE_VERS); } catch (e) { /* mode prive */ }
    if (vers && vers !== window.location.pathname) { terminer(); return; }

    var i = lireEtape();
    if (i < 0) return;
    var ici = etapeIci(i);
    if (ici >= 0) { allerA(ici); }
    else if (i < ETAPES.length) { allerA(i); }
  });
})();
