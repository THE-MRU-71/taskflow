/* Suivi en direct d'une mise a jour (page /admin/mise-a-jour).
 *
 * Interroge /admin/mise-a-jour/statut toutes les 3 secondes tant qu'une
 * mise a jour est en cours. Pendant l'installation, le service redemarre :
 * quelques requetes echouent, c'est attendu, on continue d'interroger.
 * Quand la version installee change, la page se recharge d'elle-meme.
 */
(function () {
  'use strict';
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }
  var bloc = document.getElementById('update-live');
  if (!bloc) return;
  var message = document.getElementById('update-message');
  var journal = document.getElementById('update-log');
  var demandeA = bloc.dataset.requestedAt || '';
  var depart = bloc.dataset.installed || '';
  var actif = bloc.dataset.active === '1';
  var essais = 0;

  function afficher(texte) { if (message) message.textContent = texte; }

  function tour() {
    fetch('/admin/mise-a-jour/statut', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (e) {
        essais = 0;
        if (journal && e.log) journal.textContent = e.log;
        // Resultat d'une mise a jour anterieure a la demande : on l'ignore.
        var recent = !demandeA || (e.at && e.at >= demandeA);
        if (e.pending) {
          afficher(T('Demande transmise, en attente de prise en charge...'));
        } else if (e.state === 'en_cours') {
          afficher(e.message || T('Installation en cours...'));
        } else if (recent && e.state === 'ok') {
          afficher((e.message || T('Mise a jour terminee.')) + ' ' + T('Rechargement...'));
          setTimeout(function () { window.location.reload(); }, 1500);
          return;
        } else if (recent && e.state === 'echec') {
          afficher(T('Echec :') + ' ' + (e.message || T('voir le journal.')));
          var d = bloc.querySelector('details'); if (d) d.open = true;
          return;
        } else if (e.installed && depart && e.installed !== depart) {
          window.location.reload();
          return;
        }
        setTimeout(tour, 3000);
      })
      .catch(function () {
        // Service en cours de redemarrage : normal pendant l'installation.
        essais += 1;
        afficher(T('Redemarrage du service en cours...'));
        if (essais < 200) setTimeout(tour, 3000);
      });
  }

  // Pendant une mise a jour, les boutons sont grises : le serveur refuserait
  // de toute facon une seconde demande, autant ne pas la proposer.
  if (actif) {
    document.querySelectorAll('form[action="/admin/mise-a-jour"] button')
      .forEach(function (b) { b.disabled = true; });
    setTimeout(tour, 1500);
  }
})();
