/* Rafraichissement automatique des pages de consultation.
 *
 * Principe : on refait une requete sur l'URL courante en arriere-plan, on
 * compare le <main> recu avec celui affiche, et on ne remplace que s'il a
 * change. Pas de rechargement complet : le scroll et le focus sont conserves,
 * et rien ne clignote quand il n'y a aucune nouveaute.
 *
 * Le rafraichissement est suspendu quand :
 *   - l'onglet est en arriere-plan (inutile de charger le serveur pour rien)
 *   - un champ de saisie a le focus (on ne va pas effacer ce que tu tapes)
 *   - la reponse ne contient pas de <main> vivant (session expiree, erreur)
 */
(function () {
  function T(s) { var d = window.TF_T || {}; return d[s] || s; }
  const root = document.querySelector("main[data-live]");
  if (!root) return;

  const seconds = parseInt(root.dataset.live, 10);
  if (!seconds || seconds < 5) return;

  const stamp = document.getElementById("live-stamp");
  let failures = 0;

  function isTyping() {
    // 3.6 : une tache en cours de glisser-deposer (move.js) -- remplacer la
    // page lui retirerait la case sur laquelle on va la lacher.
    if (document.documentElement.classList.contains("tf-glisse")) return true;
    // Un ajout rapide commence mais pas envoye : meme sans le focus (on a
    // clique ailleurs), remplacer la page effacerait ce qui a ete tape.
    const brouillon = document.querySelector("[data-quickadd]");
    if (brouillon && brouillon.value.trim()) return true;
    const el = document.activeElement;
    if (!el) return false;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return true;
    return el.isContentEditable === true;
  }

  function showStamp(text, dim) {
    if (!stamp) return;
    stamp.textContent = text;
    stamp.style.opacity = dim ? ".45" : "1";
  }

  function hhmm() {
    return new Date().toLocaleTimeString("fr-FR", {
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  async function refresh() {
    if (document.hidden || isTyping()) return;

    try {
      const res = await fetch(location.href, {
        headers: { "X-Requested-With": "live-refresh" },
        cache: "no-store",
      });
      if (!res.ok) throw new Error(res.status);

      const doc = new DOMParser().parseFromString(await res.text(), "text/html");
      const fresh = doc.querySelector("main[data-live]");
      if (!fresh) return; // page de connexion : la session a expire

      // second controle : l'utilisateur a pu cliquer pendant la requete
      if (isTyping()) return;

      if (fresh.innerHTML !== root.innerHTML) {
        root.innerHTML = fresh.innerHTML;
      }
      failures = 0;
      showStamp(T("a jour") + " " + hhmm(), true);
    } catch (e) {
      failures += 1;
      if (failures >= 2) showStamp(T("hors ligne"), false);
    }
  }

  setInterval(refresh, seconds * 1000);

  // reprise immediate quand tu reviens sur l'onglet
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) refresh();
  });

  showStamp(T("a jour") + " " + hhmm(), true);
})();


/* Chronometre de la barre du haut.
 *
 * Il vit en dehors du <main> que le rafraichissement automatique remplace :
 * il survit donc au changement de page comme au rafraichissement. Le decompte
 * est calcule localement a partir de l'heure de debut, et l'etat est reverifie
 * aupres du serveur de temps en temps -- ainsi un chronometre demarre depuis
 * un autre appareil apparait ici sans rechargement.
 */
(function () {
  const bar = document.getElementById("timer-bar");
  if (!bar) return;

  const link = document.getElementById("timer-link");
  const clock = document.getElementById("timer-clock");
  let startedAt = null;

  function render() {
    if (startedAt === null) {
      bar.classList.add("hidden");
      document.title = document.title.replace(/^\u23F1 [^\u2014]+ \u2014 /, "");
      return;
    }
    bar.classList.remove("hidden");

    const seconds = Math.max(Math.floor((Date.now() - startedAt) / 1000), 0);
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    clock.textContent = h
      ? h + ":" + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0")
      : m + ":" + String(s).padStart(2, "0");
  }

  async function sync() {
    try {
      const data = await (await fetch("/api/timer", { cache: "no-store" })).json();
      if (data.running) {
        startedAt = new Date(data.started_at).getTime();
        link.textContent = data.label;
        link.href = data.url;
      } else {
        startedAt = null;
      }
    } catch (e) {
      /* hors ligne : on laisse tourner le decompte local */
    }
    render();
  }

  setInterval(render, 1000);
  setInterval(sync, 30000);
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) sync();
  });
  sync();
})();
