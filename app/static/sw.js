/* Service worker de Taskflow : ce qui rend l'application installable.
 *
 * Servi a la racine (/sw.js, route dans main.py) pour couvrir tout le site :
 * un service worker ne controle que les adresses situees sous la sienne.
 *
 * Regle d'or : AUCUNE page n'est mise en cache. Les pages contiennent les
 * donnees de la personne et un jeton CSRF propre a sa session ; en garder
 * une copie sur l'appareil, c'est laisser des donnees lisibles apres la
 * deconnexion et servir des formulaires perimes. Seuls les fichiers
 * statiques sont gardes : feuille de style, scripts, polices, icones. Leur
 * adresse porte une empreinte (?v=...), donc une copie n'est jamais perimee.
 *
 * Sans reseau, une navigation affiche la page « hors ligne » plutot que
 * l'erreur du navigateur.
 */
'use strict';

var CACHE = 'taskflow-static-v2';
var HORS_LIGNE = '/static/offline.html';

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE)
      .then(function (c) { return c.add(new Request(HORS_LIGNE, { cache: 'reload' })); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys()
      .then(function (noms) {
        return Promise.all(noms.filter(function (n) { return n !== CACHE; })
          .map(function (n) { return caches.delete(n); }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

/* Garde une seule version par fichier : quand style.css?v=B arrive, la copie
   de style.css?v=A est retiree, sinon le cache grossirait a chaque mise a jour. */
function ranger(cache, requete, reponse) {
  var chemin = new URL(requete.url).pathname;
  return cache.keys().then(function (cles) {
    return Promise.all(cles.filter(function (k) {
      var u = new URL(k.url);
      return u.pathname === chemin && k.url !== requete.url;
    }).map(function (k) { return cache.delete(k); }));
  }).then(function () { return cache.put(requete, reponse); });
}

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Fichiers statiques : le cache d'abord, le reseau sinon.
  if (url.pathname.indexOf('/static/') === 0) {
    e.respondWith(
      caches.open(CACHE).then(function (cache) {
        return cache.match(req).then(function (trouve) {
          if (trouve) return trouve;
          return fetch(req).then(function (rep) {
            if (rep.ok && rep.type === 'basic') ranger(cache, req, rep.clone());
            return rep;
          });
        });
      })
    );
    return;
  }

  // Pages : toujours le reseau. Sans reseau, la page « hors ligne ».
  if (req.mode === 'navigate') {
    e.respondWith(
      fetch(req).catch(function () { return caches.match(HORS_LIGNE); })
    );
  }
  // Tout le reste (formulaires, /api/...) passe sans intervention.
});
