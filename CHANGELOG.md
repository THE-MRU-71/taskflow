# Journal des modifications - Taskflow

Chaque installation envoie par mail les versions nouvelles depuis la
precedente (voir send_changelog.py). La plus recente est en tete.

Format d'une entree : `## [MAJEUR.MINEUR] - AAAA-MM-JJ`, la date etant celle
de la publication.
  - MAJEUR (v3.0) : gros changement, fonctionnement ou installation modifies ;
  - MINEUR (v2.3) : nouvelles fonctions ;
  - troisieme chiffre (v2.2.1) : correctifs seulement.
Jusqu'a la v2.1, les versions etaient numerotees par date (2026.09.30.2).

Chaque version commence par « ### En bref » : une a trois lignes, reprises
dans Reglages > Change log (compte administrateur). Le detail suit.

## [3.10.0] - 2026-12-10

### En bref
- Categories d'un nouveau compte renommees : Travail, Personnelle,
  Administratif (Work, Personal, Administrative en anglais).
- Chacune arrive avec un champ « Type » et cinq options generiques.

### Categories de depart
- « Perso » devient « Personnelle », « Admin » devient « Administratif »
  (« Administrative » en anglais).
- Options du type : Travail = Reunion, Projet, Suivi client, Redaction,
  Autre ; Personnelle = Maison, Rendez-vous, Famille, Loisirs, Autre ;
  Administratif = Factures, Impots, Banque, Assurances, Autre. Avant, seule
  Perso avait des options.
- Une categorie creee a la main recoit le meme modele si un mot de son nom
  commence par travail/work, perso/personal, administratif/administrative
  (« Network » ou « Homework » ne recoivent donc pas celui de « work »).
- Les comptes existants ne changent pas.

 - 2026-12-10

### En bref
- Publication sur GitHub : installation sur Proxmox en une commande
  (`ct/taskflow.sh`), mise a jour avec `update` dans le conteneur.
- Configuration des mails depuis le navigateur : page au premier lancement
  (que l'on peut passer), puis Reglages > A propos pour l'administrateur.

### Configuration des mails
- Premier lancement (aucun compte, `SMTP_HOST` vide) : la connexion ouvre
  une page serveur SMTP, port, securite, identifiant, mot de passe,
  expediteur et destinataire des avis (`ADMIN_EMAIL`). Boutons : enregistrer,
  enregistrer et envoyer un test, passer l'etape.
- Ensuite, compte administrateur seul : Reglages > A propos > Envoi des
  mails, avec confirmation par son mot de passe Taskflow.
- Valeurs gardees dans `data/mail-config.json` (600), prioritaires sur
  `.env`, appliquees sans redemarrage ; « Revenir aux valeurs du .env ».
- Le mot de passe SMTP n'est jamais renvoye au navigateur (vide = inchange).
- Nouveau reglage `SMTP_SSL` : SSL des la connexion sur un autre port que 465.

### Publication
- Script d'installation au format Proxmox VE Helper-Scripts : `ct/taskflow.sh`
  (cree le conteneur), `install/taskflow-install.sh` (installe l'application
  avec uv et Python 3.13), `json/taskflow.json` (fiche de l'application).
- Licence MIT.
- Conges, jours feries et fermeture de fin d'annee (Reglages >
  Personnalisation) : capacite nulle ces jours-la, pas de mails pendant,
  annonce dans le recap du matin.
- Duree estimee d'une tache : champ libre (« 1h30 », « 45min », « 90 »,
  « 1,5h »), gardee exactement sans etre ramenee a un palier.
- Visite guidee : « Terminer » ramene au tableau de bord (« Passer » et la
  croix laissent sur la page en cours).
- Mise a jour depuis les releases GitHub : Reglages > A propos > Mettre a
  jour affiche la derniere release du depot (UPDATE_REPO) et l'installe en un
  clic. Le service root telecharge l'archive jointe a la release, verifie son
  empreinte sha256, puis suit le chemin habituel (retour automatique en cas
  d'echec). Jeton facultatif (UPDATE_GITHUB_TOKEN) pour un depot prive.
  Verification toutes les 6 heures (UPDATE_CHECK_HOURS) ou a la demande.
- build.sh ecrit aussi taskflow-vX.Y.Z.tar.gz.sha256 et affiche la commande
  de publication de la release.
- Correctif : avec le nouveau nom d'archive, la version etait mal lue par le
  service de mise a jour (archive refusee).
- Confidentialite et mentions legales generiques : sans reglage, la page ne
  nomme ni lieu, ni service devant le site, ni autorite de controle, et
  n'annonce pas de sauvegardes chiffrees. Nouveaux reglages LEGAL_CDN,
  LEGAL_AUTHORITY, BACKUP_ENCRYPTED et LEGAL_NONPROFIT pour les ajouter.
- Devise par defaut des budgets de projet : « € ».
- Le projet s'appelle desormais simplement Taskflow : archives nommees
  `taskflow-vX.Y.tar.gz`. Le bouton « Mettre a jour » accepte toujours
  l'ancien nom `taskflow-light-vX.Y.tar.gz`.
- Encart de soutien retire (PayPal, « offrir un cafe », page /support) :
  reglages SUPPORT_* supprimes, ligne « Dons » retiree de la page de
  confidentialite.
- Valeurs personnelles retirees des exemples : `.env.example` livre un domaine
  d'exemple, `SECURE_COOKIES=false` (premiere connexion possible en http),
  `CHANGELOG_EMAIL` vide. Les sous-traitants (`SMTP_PROVIDER`,
  `BACKUP_PROVIDER`) sont vides par defaut : la page de confidentialite
  affiche alors une formulation generique.
- `install.sh` ne propose plus de fuseau par defaut : vide = rester en UTC.
- Une instance deja installee garde son `.env` : rien ne change pour elle.

## [3.8.2] - 2026-12-10

### En bref
- Visite guidee : transitions entre les bulles. Le projecteur glisse d'un
  element a l'autre au lieu de sauter.

### Visite guidee
- Sur une meme page, la bulle s'efface, le projecteur et la bulle glissent
  ensemble vers l'element suivant, puis la bulle reapparait. Un anneau
  pulse une fois autour de l'element designe.
- Avant de changer de page, le voile s'estompe ; a l'arrivee, il
  s'assombrit et la bulle se pose en douceur. Meme fondu en fin de visite.
- Points d'avancement : l'etape en cours s'etire en pastille, les etapes
  deja vues restent teintees.
- Un double clic sur Suivant ne saute plus d'etape pendant une transition.
- « Reduire les animations » (reglage du systeme) coupe tous ces effets.

## [3.8.1] - 2026-12-07

### En bref
- Page de connexion au téléphone : l'aperçu animé du Planning est
  maintenant visible (il était masqué sous 900 px de large).

### Page de connexion
- Au téléphone et sur tablette, l'aperçu passe en version compacte entre le
  logo et le formulaire : le titre « Trop chargé mercredi ? On déplace. » et
  le graphique animé, réduit. Le formulaire reste visible sans défiler sur
  un téléphone courant.
- Très petits écrans (moins de 640 px de haut, ex. iPhone SE) : l'aperçu
  reste masqué, pour que le formulaire passe en premier.
- Le réglage « réduire les animations » du système fige toujours l'aperçu
  sur sa dernière image.

## [3.8] - 2026-12-06

### En bref
- Nouvelle fiche de tâche : deux colonnes, chronomètre en haut à droite,
  et une barre du bas avec « Enregistrer » et « Marquer terminée ».

### Fiche de tâche
- À gauche ce qu'on remplit : échéance, durée estimée en un clic (30 min,
  1h, 2h, 4h, 8h, ou une durée exacte), aperçu du créneau pour s'y mettre au
  plus tard, Repousser, notes, étapes. À droite ce qui sert pendant le
  travail : chronomètre, catégorie, priorité, récurrence et rappels.
- Chronomètre : remonté tout en haut à droite (avant : tout en bas), il
  avance en direct, montre le temps passé par rapport à l'estimation et la
  liste des créneaux. Le démarrer fait passer la tâche « En cours ».
- « Enregistrer » reste sur la fiche (avant : retour à la liste).
- « Marquer terminée » demande d'abord combien de temps ça a vraiment pris
  (le temps du chronomètre est proposé, sinon l'estimation), puis enregistre
  les modifications ET termine la tâche en une fois ; le chronomètre de la
  tâche s'arrête. Une tâche terminée affiche un bandeau avec sa durée réelle
  (modifiable) et un bouton « Rouvrir » qui ramène sur la fiche.
- Au téléphone, le chronomètre passe juste sous le titre et la barre du bas
  se pose au-dessus des onglets.

### Corrigé
- Enregistrer une tâche effaçait la durée réelle calculée par le
  chronomètre quand le champ n'était pas envoyé : elle reste désormais.
- Terminer une tâche récurrente : un seul message réunit « terminée » et
  la date de la prochaine occurrence (le second écrasait le premier).

## [3.7.1] - 2026-12-06

### En bref
- Vue jour : fais glisser une tâche vers le haut ou le bas pour changer
  l'heure de son échéance.

### Vue jour : changer l'heure d'une tâche
- Dans la vue jour du Calendrier, une tâche s'attrape (souris : clic puis
  on bouge ; téléphone : appui long de 0,4 s) et se déplace verticalement.
  Elle s'aimante au quart d'heure et affiche sa nouvelle fenêtre
  (« 10:15 – 12:15 · échéance 12:15 ») pendant qu'on la déplace.
- Au lâcher, l'échéance devient la fin du bloc ; la durée estimée ne change
  pas. Le cycle de rappels repart de zéro, comme pour un changement de jour.
- Refusé : une heure déjà passée (message d'erreur), une tâche terminée,
  une tâche d'un autre compte. Échap annule ; un simple clic ouvre toujours
  la fiche de la tâche.
- Pour changer de jour, rien ne change : glisser-déposer dans le Calendrier
  ou le Planning.

## [3.7] - 2026-12-06

### En bref
- Réunit la 3.6.1 (vue jour, glisser-déposer, nouvelle page de connexion)
  et la connexion avec Google, développée en parallèle.
- Connexion avec Google : bouton « Continuer avec Google », liaison depuis
  Réglages, et demande d'accès sans lien de confirmation.

### Connexion avec Google
- Bouton « Continuer avec Google » sur la page de connexion et sur le
  formulaire de demande d'accès. Il n'apparaît que si GOOGLE_CLIENT_ID et
  GOOGLE_CLIENT_SECRET sont remplis (procédure dans le README).
- Même adresse qu'un compte existant, confirmée des deux côtés : les comptes
  sont reliés automatiquement et un mail prévient le titulaire. Un compte
  Taskflow jamais confirmé n'est pas relié (protection contre un compte créé
  d'avance avec l'adresse de quelqu'un d'autre).
- Pas de compte : la demande d'accès part avec l'adresse vérifiée par
  Google, sans lien de confirmation. Pendant qu'elle attend, le bouton le
  dit ; une fois acceptée, il crée et ouvre le compte.
- Réglages : carte « Connexion avec Google » pour relier ou délier. Un
  compte créé avec Google reçoit un lien pour choisir son mot de passe.
- Sécurité : OpenID Connect avec PKCE, state et nonce à usage unique,
  contrôle de l'émetteur, du destinataire et de l'expiration. Aucun jeton
  d'accès gardé ; portées openid, email et profile seulement. Aucune
  dépendance ajoutée.
- Confidentialité et mentions légales : ce qui est reçu de Google, transfert
  vers ses serveurs, durée de la liaison et cookie, en français et en anglais
  (affiché seulement quand Google est configuré). L'export des données
  inclut les comptes reliés.

### Corrigé
- Un test de la saisie rapide échouait le samedi (« lundi » s'y affiche
  « après-demain »). L'application était juste, seul le test était trop strict.

## [3.6.1] - 2026-12-06

### En bref
- Calendrier : un clic sur un jour ouvre la journée heure par heure, comme
  un agenda (tâches, activités, durées).
- Nouvelle page de connexion : le formulaire à gauche, un aperçu animé du
  Planning à droite.
- Visite guidée : une étape sur le glisser-déposer ; tâches à la même heure
  rangées par priorité puis par durée.

### Vue jour du Calendrier
- Un clic sur le numéro d'un jour, ou n'importe où dans sa case (hors
  tâche, activité ou « + »), ouvre `/calendar/day/AAAA-MM-JJ`.
- Une grille de 7 h à 20 h (elle s'étend si un bloc en sort), avec :
  - les activités à leur vraie heure, en ambre ;
  - les tâches posées sur la fenêtre qui finit à leur échéance, selon leur
    durée estimée (2 h pour 17 h → 15 h - 17 h). C'est le moment où il
    faudrait s'y mettre au plus tard, pas un rendez-vous : ces blocs sont
    hachurés, et la page le dit ;
  - les blocs qui se chevauchent placés côte à côte ;
  - une ligne rouge à l'heure actuelle, le jour même.
- À côté : la charge du jour face à la capacité, la liste « Au programme »
  dans l'ordre des heures, et « + Ajouter une tâche ce jour ».
- Navigation jour précédent / suivant, Aujourd'hui, retour au mois. Un clic
  sur un bloc ouvre la fiche de la tâche ou de l'activité.

### Nouvelle page de connexion
- À gauche : le formulaire (Connexion ou Créer un compte), « Mot de passe
  oublié ? » à côté du champ, le lien d'inscription ou de demande d'accès
  selon le mode, la page confidentialité.
- À droite : une semaine trop chargée mercredi, et une « Réunion » qui glisse
  à vendredi. Pur CSS, aucune donnée réelle, aucun script.
- Masqué sous 900 px de large (le téléphone garde le formulaire seul) ; image
  figée sur la fin de l'histoire si le système demande de réduire les
  animations. Français et anglais.
- Les pages mot de passe oublié, réinitialisation et demande d'accès ne
  changent pas.

### Visite guidée
- Nouvelle étape au Planning, juste après « Quand la semaine coince », sur le
  bloc « Jour par jour » : « Ou déplace-la toi-même ».

### Tâches à la même heure
- À échéance identique, le Calendrier, la vue jour et le Planning rangent
  maintenant les tâches dans le même ordre : priorité haute d'abord, puis la
  plus longue, puis l'ordre de création. Avant, l'ordre n'était pas défini.

### Fichiers
- Nouveaux : `app/dayview.py`, `app/templates/calendar_day.html`.
- Modifiés : `app/main.py` (route `/calendar/day/...`, `ordre_taches()`),
  `login.html`, `calendar.html`, `replan.html`, `style.css`, `ui.js`,
  `tour.js`, `i18n.py`, les deux catalogues de traduction.
- Aucune colonne, aucune migration.

## [3.6] - 2026-12-06

### En bref
- Glisser-déposer : dans le Calendrier et le « Jour par jour » du Planning,
  on attrape une tâche et on la lâche sur un autre jour pour changer son
  échéance.

### Glisser-déposer
- À la souris : on clique sur une tâche et on la fait glisser. Au
  téléphone : appui long (0,4 s), puis on glisse. Un balayage rapide fait
  toujours défiler la page, et un simple clic ouvre toujours la fiche.
- Une étiquette suit le pointeur avec le titre et le jour visé ; la case ou
  la ligne visée s'encadre. Échap annule.
- Seule la journée change : l'heure de l'échéance est conservée et le cycle
  de rappels repart de zéro, comme avec « Appliquer » dans le Planning.
- Refusé : un jour déjà passé (message d'erreur), une tâche terminée, une
  tâche d'un autre compte.
- Au téléphone, le Calendrier cache les jours vides : pendant un glisser, les
  jours à venir réapparaissent pour qu'on puisse y lâcher la tâche. Près du
  haut ou du bas de l'écran, la page défile toute seule.

### Aussi
- Le Calendrier et le Planning affichent maintenant le message qui suit une
  action. Avant, celui de « Appliquer » ne s'affichait pas sur le Planning et
  ressortait plus tard sur une autre page.
- Pas de rafraîchissement automatique de la page pendant un glisser.

### Fichiers
- Nouveaux : `app/static/move.js`, `app/templates/_move_form.html`.
- Modifiés : `app/main.py` (route `/tasks/<id>/move`, messages du Calendrier
  et du Planning), `calendar.html`, `replan.html`, `base.html`,
  `style.css`, `live.js`, `i18n.py`, les deux catalogues de traduction.
- Aucune colonne, aucune migration.
## [3.5.1] - 2026-12-04

### En bref
- Guide vidéo « Fête » en anglais, et correction de « Data controller » dans
  le budget anglais.

### Guide en anglais
- La vidéo du guide « Fête » existe maintenant en anglais (interface,
  exemples et légendes en anglais). La page du guide montre celle de la
  langue du site.
- Le script de tournage (outils/guides/) prend la langue en argument.

### Corrigé
- Budget en anglais : au-dessus des tableaux de groupes et dans l'export
  Excel, « Responsable » devenait « Data controller » (le terme de la page
  Confidentialité). C'est maintenant « Person in charge ».

## [3.5] - 2026-12-04

### En bref
- Projets : on ajoute quelqu'un avec son User ID (ex. Thomas0326) au lieu de
  son adresse mail.
- Projets : une catégorie au choix à la création (Fête, Général). La Fête
  garde le budget et les participants.
- Guide vidéo « Fête » : bouton « Guide d'utilisation : Fête » sur le
  projet et sur son budget.

### Catégories de projet
- « Nouveau projet » demande une catégorie. « Fête » = tâches + page
  Budget et participants (tarifs, groupes, paiements, dépenses, export
  Excel). « Général » = tâches seulement, sans budget.
- Les projets existants deviennent des « Fête » : ils ne perdent rien.
- Les modèles vivent dans app/modeles_projet.py : pour en créer un nouveau,
  on y ajoute une entrée (nom, description, budget oui/non, exemples) et
  ses traductions dans app/locales/.
- Les exemples des champs sont génériques (Famille Dupont, Jean Dupont,
  Adulte à 1000...) et suivent la catégorie choisie.

### Guide d'utilisation par catégorie
- Les projets « Fête » ont un bouton « ▶ Guide d'utilisation : Fête », sur
  la page du projet et sur Budget et participants. Il ouvre une vidéo de
  1 min 35 tournée dans l'application (inviter les organisateurs, tarifs,
  groupes, argent reçu, dépenses, export Excel), suivie des mêmes étapes
  par écrit.
- Vidéo sans son, légendes en français ; les étapes écrites sont traduites.
- Un modèle déclare son guide dans app/modeles_projet.py (« guide »,
  « etapes ») ; sans guide, pas de bouton. Les scripts qui ont filmé la
  vidéo sont dans outils/guides/ pour refaire celle d'un futur modèle.

### User ID
- Chaque compte reçoit un User ID : le début de son adresse mail suivi de
  4 chiffres tirés au hasard (ex. Thomas0326). Les comptes existants le
  reçoivent automatiquement au premier démarrage de la 3.5.
- Il s'affiche en haut à droite de la page Projets, avec une bulle (?) qui
  explique à quoi il sert. Un clic sur le code le copie.

### Inviter dans un projet
- Le champ « Inviter » demande le User ID de la personne (majuscules et
  minuscules indifférentes). Aucune liste de comptes n'est proposée.
- Réponse claire : « Thomas0326 a été ajouté(e) au projet » ou « Le User ID
  n'existe pas ». La personne reçoit toujours le mail et doit accepter
  l'invitation depuis sa page Projets.
- Les invitations en attente montrent le User ID, plus l'adresse mail.
- Chaque essai, réussi ou non, compte dans la limite de 20 invitations par
  jour : on ne peut pas deviner les codes à la chaîne.

## [3.4] - 2026-12-03

### En bref
- Assistant IA local, à l'essai pour le compte administrateur seul : un
  bouton « ? » répond aux questions d'utilisation de Taskflow.

### Assistant IA (essai)
- Bouton rond « ? » en bas à droite (à gauche au téléphone), visible du seul
  compte ADMIN_EMAIL, et seulement si ASSISTANT_ENABLED=true dans le .env.
- Le modèle tourne sur ton serveur Ollama (OLLAMA_URL, OLLAMA_MODEL). Il
  répond à partir d'un guide d'utilisation : app/assistant_guide.md. Pour
  améliorer ses réponses, c'est ce fichier qu'on enrichit.
- Il suit le fil de la conversation (6 derniers messages) ; « Effacer »
  repart de zéro.

### Sécurité et confidentialité
- Il ne lit aucune tâche, aucun projet, aucune adresse : seul le guide et la
  question partent vers le modèle. Il n'écrit rien en base.
- Les questions ne sont jamais enregistrées sur le serveur ; le fil vit dans
  l'onglet du navigateur et disparaît à sa fermeture. Les journaux ne notent
  que les erreurs, sans le texte.
- Réponses insérées comme du texte, jamais comme du HTML ; jeton CSRF
  obligatoire ; 30 questions par heure au plus ; route introuvable (404) pour
  tous les autres comptes.
- Ollama n'a pas d'authentification : n'autorise que l'IP de la LXC Taskflow
  à joindre le port 11434.

### À savoir
- Désactivé par défaut. Ajoute au .env : ASSISTANT_ENABLED=true,
  OLLAMA_URL=http://IP_OLLAMA:11434 et OLLAMA_MODEL=qwen3.5:4b, puis
  redémarre le service.
- Pages Confidentialité et mentions légales inchangées : l'essai est réservé
  à l'administrateur.

## [3.3.1] - 2026-12-03

### En bref
- Mode sombre : les filtres sélectionnés (« À faire », « Toutes catégories »,
  catégories) sont de nouveau lisibles.

### Correctifs
- Page Tâches et autres filtres en pastilles : en thème sombre, la pastille
  active avait un fond clair et un texte blanc, donc invisible. Le texte prend
  maintenant la couleur du fond des cartes, lisible dans les deux thèmes.
- Designer (admin) : les designs Prism et Mosaic gardent un texte lisible sur
  leurs pastilles actives, y compris en sombre.

## [3.3] - 2026-11-29

### En bref
- Budget des projets : tarifs, groupes de participants, qui encaisse, qui a
  payé combien, dépenses et résultat. Remplace le tableur de la fête, avec
  un export Excel.

### Billetterie
- Dans un projet, bouton « Budget et participants ». Tu définis les tarifs
  (ex. Adulte 1 300, Adolescent 900, 15-17 ans et dance only 900) et la
  devise affichée (« € » par défaut).
- Un groupe = une ligne de ton tableau (Famille Dupont, Amis du club...) :
  nombre de personnes par tarif, responsable qui encaisse (un membre du
  projet ou un simple nom) et une note. Taskflow calcule le dû, le payé et le
  reste de chaque groupe, avec un sous-total par responsable (ton « SOUS
  TOTAL MC ») et le total général.
- Paiements : montant, date, moyen (espèces, carte, virement...) et qui l'a
  saisi. Le montant est pré-rempli avec ce qui reste à payer. Les montants se
  tapent comme on veut : 1300, 1 300, 1,300 ou 1 300,50.
- Tâche d'encaissement : un clic crée « Encaisser le reste de ... » chez le
  responsable, avec ses rappels. Elle se termine toute seule au dernier
  paiement, et se rouvre si un paiement est retiré ou si un prix augmente.

### Dépenses et résultat
- Dépenses avec catégorie, montant prévu, montant réel et « payée ».
- Résultat prévu : recette attendue − dépenses (réel quand il est connu).
  Résultat à ce jour : encaissé − dépenses déjà payées.

### Export Excel
- « Télécharger en Excel » : 4 feuilles (Résumé, Groupes avec sous-totaux,
  Paiements, Dépenses). Les montants sont de vrais nombres, donc les sommes
  marchent dans Excel. Aucune dépendance de plus à installer sur le serveur.

### Droits et confidentialité
- Tous les membres voient le budget. Le propriétaire modifie tout. Un membre
  crée ses groupes, modifie ceux dont il est responsable et y saisit les
  paiements. Tarifs et dépenses : propriétaire seulement.
- Un groupe porte un nom et des nombres de personnes, pas la liste des
  invités : moins de données personnelles sur le serveur. Tout est effacé avec
  le projet. La page confidentialité le précise.
- Un membre qui quitte le projet : ses groupes gardent son nom, mais il n'en
  est plus responsable.

### À savoir
- Le budget a d'abord été livré le 29 novembre dans une archive nommée par
  erreur « v3.1 ». Elle ne contenait pas le Designer de la 3.2 : ne pas
  l'installer. La 3.3 contient le Designer (3.1, 3.2) et le budget.
- Le budget n'a pas d'organisation propre dans les habillages du Designer :
  il garde sa mise en page habituelle, avec les couleurs de l'habillage.

## [3.2] - 2026-11-16

### En bref
- Designer (administrateur seul) : chaque habillage a maintenant sa propre
  organisation des pages, et plus seulement ses couleurs.

### Une organisation par habillage
- Jusqu'ici les Tâches, le Calendrier ou les Activités gardaient la même
  structure dans les cinq habillages. Désormais :

  | | Tableau de bord | Tâches | Calendrier | Activités |
  |---|---|---|---|---|
  | Graphite | chiffres en colonne à côté de la charge | lignes denses, actions au survol | agenda : une ligne par jour occupé | lignes denses |
  | Prism | tâches en tuiles | grille de tuiles | cases détachées | tuiles |
  | Mosaic | En retard / Aujourd'hui / Cette semaine en colonnes | filtres dans un volet à gauche | en-têtes pleins, bandeau de date | explications dans un volet à droite |
  | Atelier | une colonne centrée | une colonne centrée | grille sans traits, date du jour en pastille | une colonne centrée |
  | Lagoon | charge à gauche, quatre chiffres en carré | filtres et ajout rapide à droite | semaines en bandes, aujourd'hui en lagon | tuiles sur deux colonnes |

- Projets en tuiles (Prism, Mosaic, Lagoon) ; Planning « jour par jour » en
  tuiles de sept jours (Prism, Mosaic).
- Ces organisations valent à partir de 901 px de large. En dessous, les pages
  gardent leur empilement habituel en une colonne.

### À savoir
- Le tour guidé n'a pas été adapté : avec un habillage actif, ses bulles
  peuvent pointer à côté ou dans un ordre qui ne suit plus la page. Il reste
  exact avec l'interface d'origine.
- L'agenda de Graphite masque les jours sans tâche ni activité ; un mois vide
  n'affiche donc que la date du jour.

### Ce que ça ne touche pas
- Les autres comptes : les gabarits n'ont reçu que des enveloppes sans style
  (`dash-top`, `tasks-layout`, `act-layout`...) et l'attribut `data-page` de
  `<main>`. Sans habillage, l'affichage est identique à la 3.1.
- Aucune route, aucune donnée, aucun script : uniquement `designs.css` et
  quatre gabarits (`base`, `dashboard`, `tasks`, `activities`).

## [3.1] - 2026-11-15

### En bref
- Compte administrateur : nouvel onglet « Designer » pour essayer cinq
  habillages de l'interface sur ses propres pages. Rien ne change pour les
  autres comptes.

### Designer (administrateur seul)
- Onglet « Designer » dans la barre, et bouton dans Réglages > À propos.
  Cinq habillages au choix, plus le retour à l'interface d'origine :
  Graphite (sombre, dense), Prism (barre violette, cartes arrondies), Mosaic
  (panneaux blancs, couleurs franches), Atelier (blanc, titres fins) et
  Lagoon (bandeau lagon foncé, navigation en pastilles).
- Un habillage s'applique à toutes les pages existantes, avec tes vraies
  données. Il change les couleurs, les polices, les cartes, les boutons et
  la navigation (barre latérale à partir de 1181 px de large pour quatre
  d'entre eux). Les pages elles-mêmes et leur fonctionnement sont inchangés.
- Tant qu'un habillage est actif, il impose son thème et sa couleur
  d'accent ; tes réglages reviennent avec l'interface d'origine.
- Au téléphone, la navigation du bas ne bouge pas : seules les couleurs
  changent. Sous 1181 px de large, l'onglet « Designer » est masqué faute de
  place : passer par Réglages > À propos.

### Ce que ça ne touche pas
- Les autres comptes ne reçoivent ni l'onglet, ni la feuille de style, ni
  l'attribut : leurs pages sont identiques à la 3.0. `/admin/designer` leur
  répond 404, comme les autres pages d'administration.
- Aucune colonne, aucune migration, aucun cookie de plus : le choix est gardé
  dans la session et disparaît à la déconnexion.
- Aucune police ni ressource extérieure : les habillages n'utilisent que les
  polices déjà servies par Taskflow et celles du système.

### Fichiers
- Nouveaux : `app/designs.py`, `app/static/designs.css`,
  `app/templates/admin_designer.html`.
- Modifiés : `app/main.py` (deux routes), `app/templates/base.html`,
  `app/templates/settings.html`, `app/static/style.css` (une règle), les
  deux catalogues de traduction.

## [3.0] - 2026-11-15

### En bref
- Projets partagés : une fête, un déménagement, un dossier à plusieurs.
  Chacun reçoit ses tâches dans son tableau de bord et son Planning, et tout
  le monde suit l'avancement sur la page du projet.

### Projets partagés
- Nouvel onglet « Projets ». Tu crées un projet, tu invites d'autres comptes
  Taskflow par leur adresse mail, puis tu confies des tâches à chacun (ou à
  toi-même) : intitulé, échéance, durée prévue.
- Une tâche confiée arrive dans la liste de la personne, avec ses rappels,
  son Planning et sa charge habituels. Son temps réel n'alimente que SA
  propre estimation. Elle reçoit un mail (dans sa langue), sauf si c'est toi.
- La page du projet montre l'avancement global et, par personne, ses tâches.
- Le propriétaire invite, retire un membre, confie ou retire n'importe quelle
  tâche, renomme ou supprime le projet. Un membre ajoute des tâches, confie
  les siennes à un autre membre, change son nom ou quitte le projet.
- L'invitation apparaît sur le tableau de bord et dans « Projets ». Elle reste
  valable 14 jours, puis elle est effacée avec l'adresse.

### Confidentialité
- Des tâches des autres, les membres voient seulement l'intitulé, l'échéance,
  la durée prévue et si elle est terminée. Jamais les notes, le temps passé,
  les fichiers, la catégorie ni les autres tâches. Chacun reste seul à pouvoir
  ouvrir et modifier ses propres tâches.
- Les membres se voient sous le nom choisi pour le projet, pas sous leur
  adresse mail. Seul le propriétaire voit les adresses qu'il a invitées.
- Inviter une adresse donne la même réponse qu'un compte existe ou non : la
  page ne révèle pas qui est inscrit. Le mail ne part que vers un compte à
  l'adresse confirmée.
- Une tâche qui change de mains (réattribution, départ, compte supprimé) part
  avec son intitulé, son échéance, sa durée et ses étapes. Les notes, le temps
  passé et les fichiers sont effacés. Les tâches terminées restent à qui les a
  faites.
- Le propriétaire supprime le projet ou son compte : chacun garde ses tâches,
  qui redeviennent personnelles.
- La page confidentialité a une nouvelle section « Projets partagés », et
  l'export de tes données inclut tes projets.

### Autres
- Barre du téléphone : 7 onglets, chacun garde au moins 45 px de large sur un
  écran de 320 px (vérifié).
- Limites : 20 personnes par projet (invitations comprises), 50 projets par
  compte, 20 invitations par jour.

## [2.9] - 2026-11-15

### En bref
- Estimation plus juste quand la quantité change : Taskflow sépare une part
  fixe et une part par unité (« 2 h de base + 6 min par personne »).

### Estimation : base + par unité
- Avant, la durée était proportionnelle à la quantité : une fête pour 10
  personnes faite en 3 h donnait 30 h pour 100. Or une partie du travail ne
  dépend pas du nombre (trouver la salle, faire le planning).
- Dès qu'une catégorie (ou un type) compte au moins 3 tâches terminées avec
  des quantités allant au moins du simple au double, Taskflow calcule les
  deux parts sur ton historique. Exemple : 3 h pour 10, 5 h pour 30, 11 h
  pour 90 donnent 2 h de base + 6 min par personne, soit 12 h pour 100.
- Le formulaire l'affiche en clair : « Suggestion : 12h (… 2h de base +
  6min par unité) ». Une part par unité sous la minute s'affiche en
  secondes (« 24 s » par document).
- Au-delà de la plus grande quantité déjà faite, la suggestion le signale :
  le calcul est prolongé, à vérifier.
- Une tâche qui a dérapé (plus du double de la durée prévue par le calcul)
  est écartée. Les petites quantités, elles, sont gardées : avec une part
  fixe, il est normal qu'elles prennent plus de temps par unité.
- Sinon, rien ne change : moins de 3 tâches, quantités trop proches, ou
  durée simplement proportionnelle → calcul par unité comme avant. Jamais de
  « base » toutes catégories confondues : les quantités n'y parlent pas de
  la même chose.
- Pour en profiter : Réglages > Personnalisation > ta catégorie > champs,
  ajoute un champ « Quantité » (ex. « Nombre de personnes », « Nombre de
  documents »).

## [2.8.2] - 2026-11-06

### En bref
- Visite guidée au téléphone : la bulle ne cache plus le bouton « + » ni
  l'élément qu'elle présente.

### Détail
- Étape « Créons ta première tâche » : au téléphone, le bouton « + » flotte
  en bas à droite, exactement sous la bulle de la visite, qui le cachait. La
  bulle passe maintenant en haut de l'écran quand la cible est en bas.
- Au téléphone, l'élément présenté remonte juste sous la barre du haut au
  lieu d'être centré : sur les petits écrans, sa moitié basse passait sous
  la bulle (graphique de charge, champ durée, rappels...).
- Sur un écran de 320 px (iPhone SE de première génération), le bouton
  « Suivant » sortait de la bulle : les boutons passent à la ligne.
- Ordinateur : aucun changement.

## [2.8.1] - 2026-11-06

### En bref
- Au téléphone, Taskflow propose maintenant de s'installer sur l'écran
  d'accueil ; le bilan du mois n'a plus la ligne Planning.

### Détail
- Téléphone : le tableau de bord invite à installer Taskflow sur l'écran
  d'accueil, avec la marche à suivre selon l'appareil (iPhone : Partager >
  Sur l'écran d'accueil ; Android : bouton Installer ou menu du navigateur).
  Invisible sur ordinateur et une fois l'application installée ; « Plus
  tard » la cache 30 jours sur cet appareil. Avant, l'explication n'existait
  que dans Réglages.
- Bilan du mois : la ligne « Planning » (décalages proposés / appliqués) est
  retirée du mail. Les chiffres restent sur la page Candidatures.

## [2.8] - 2026-11-06

### En bref
- Message à tous les comptes, dans l'application et/ou par mail, en français
  et en anglais selon la langue de chacun.
- Bilan du mois par mail le 1er : combien de comptes ont utilisé le service,
  sans aucun nom.

### Message à tous
- Nouveau formulaire « Écrire un message » en haut de la page Annonces,
  pré-rempli avec un appel aux retours (français et anglais), modifiable.
- Bandeau dans l'application et/ou mail ; version anglaise facultative,
  envoyée aux comptes en anglais (sinon, le français) ; bouton « Donner mon
  avis » vers le formulaire de retour.
- Mail aux seuls comptes confirmés et non suspendus, au plus un tous les
  30 jours (BROADCAST_MAIL_MIN_DAYS). Un envoi dont aucun mail n'est parti
  ne compte pas. Le bandeau seul n'est pas limité.
- Historique : nombre de mails envoyés pour chaque message.
- Page confidentialité : paragraphe « Messages du service ».

### Bilan du mois
- Le 1er de chaque mois à 8 h 20, mail à l'administrateur : comptes actifs
  sur le total, nouveaux comptes, comptes suspendus, tâches terminées, écart
  d'estimation, décalages du Planning, demandes en attente, stockage.
  Aucun nom ni aucune adresse. MONTHLY_REPORT=false pour l'arrêter.
- Bouton « Recevoir le bilan du mois maintenant » sur la page Candidatures.
- Compte actif = venu au moins un jour dans le mois. Pour le savoir, l'app
  note désormais le jour de la dernière visite (le jour seulement, au plus une
  écriture par jour) : une session reste ouverte des semaines, la date de
  connexion seule ne suffisait pas.

### Corrections
- Purge des comptes dormants : le jour de la dernière visite compte aussi.
  Avant, quelqu'un qui gardait sa session ouverte et venait chaque jour
  pouvait recevoir l'avertissement d'inactivité au bout de 11 mois.
- Récap du matin en anglais : « Wednesday 4 November » (le mois perdait sa
  majuscule).

### Tests
- 1092 -> 1117 tests : section 117.

## [2.7] - 2026-10-25

### En bref
- Phase de test : tu vois si les estimations s'améliorent et si le Planning
  sert ; rappel des demandes d'accès qui attendent, retour demandé à 3 semaines.
- Prise en main plus simple : capacité demandée à l'arrivée, formulaire de
  tâche allégé, aides « ? » sur les mots du métier.
- Correctif : sur la fiche d'une tâche avec échéance, le bouton Enregistrer
  ne faisait plus rien dans le navigateur.

### Suivi de la phase de test
- Tableau de bord : « Précision de tes estimations », l'écart moyen entre
  durée estimée et temps réel, mois par mois. La même courbe, tous comptes
  confondus, est sur la page Candidatures.
- Page Candidatures : décalages proposés et appliqués par le Planning, par
  mois. Compteurs anonymes, sans lien avec un compte (page confidentialité
  complétée).
- Mail à l'administrateur quand une demande attend depuis plus de 3 jours
  (CANDIDATURE_REMIND_DAYS), puis tous les 3 jours tant qu'elle attend.
- 21 jours après la création du compte (FEEDBACK_AFTER_DAYS), les personnes
  qui l'ont accepté dans leur demande reçoivent une fois un mail avec trois
  questions ; le lien ouvre le formulaire de retour déjà rempli.

### Prise en main
- Page d'accueil : un champ d'ajout rapide en haut, et la question « combien
  d'heures travailles-tu par jour, quels jours ? ». Tant qu'elle reste sans
  réponse, un rappel discret s'affiche sur le tableau de bord.
- Nouvelle tâche : récurrence, rappels et priorité repliés sous « Plus
  d'options » (ouverts d'office en modification dès qu'ils ont été changés).
- Bulles « ? » sur capacité, charge, « Je peux m'engager pour quand ? » et
  « Travail à caser ».

### Administration
- Suspendre un compte depuis la page Candidatures (adresse saisie à la main,
  la page ne liste toujours pas les comptes) : connexion et mails coupés,
  sessions fermées, données gardées, réactivation en un clic. Un compte
  suspendu n'est pas visé par la purge des comptes dormants.
- Note privée sur chaque demande d'accès, effacée avec la demande.
- Ancienneté des demandes affichée (en rouge au-delà de 3 jours).
- Alerte mail quand le disque passe sous 2 Go libres (DISK_ALERT_MB), avant
  le blocage des envois de fichiers.

### Corrections
- Fiche d'une tâche avec échéance : le bloc « Repousser » contenait des
  formulaires imbriqués dans celui de la tâche ; le navigateur fermait alors
  le formulaire principal trop tôt et « Enregistrer » ne faisait plus rien.
  Le bloc est sorti du formulaire, et un test vérifie désormais qu'aucune
  page ne contient de formulaire imbriqué.
- Téléphone : la fiche d'une tâche débordait de l'écran (saisie de créneaux).
- Capacité quotidienne bornée entre 30 min et 16 h.
- Test de l'ajout rapide qui échouait le dimanche (« lundi » affiché
  « demain »).

### Tests
- 1045 -> 1092 tests : section 116.

## [2.6] - 2026-10-20

### En bref
- Entrée sur demande : un formulaire « Demander un accès », et une page
  Candidatures pour accepter, refuser ou inviter directement.
- Mises à jour plus sûres : contrôle de santé réel, retour automatique à la
  version précédente si une installation échoue.

### Inscription sur candidature
- Nouveau réglage REGISTRATION_MODE : candidature (défaut), open ou closed.
  En candidature, « Pas encore de compte ? » mène à un formulaire : prénom
  ou pseudo, adresse, activité, ce que la personne veut organiser, outil
  actuel, comment elle a connu Taskflow, accord pour un retour.
- Le candidat confirme d'abord son adresse ; l'administrateur reçoit ensuite
  un mail avec tout le détail et traite la demande dans Réglages > À propos >
  Candidatures. Acceptée : invitation valable 7 jours pour choisir son mot de
  passe (compte créé avec l'adresse déjà confirmée). Refusée : mail poli
  facultatif.
- Invitation directe d'une adresse, renvoi (l'ancien lien cesse de
  fonctionner) et annulation.
- Protections : champ piège contre les robots, limites par adresse IP et par
  adresse visée, plafond de 200 demandes en attente, même réponse que
  l'adresse ait un compte ou non.
- Données personnelles : aucune adresse IP ; demande non confirmée effacée
  après 48 h, refusée ou invitation inutilisée après 30 jours, acceptée dès
  que le compte existe. Page confidentialité complétée.
- Sur une instance neuve, le premier compte s'inscrit librement.

### Fiabilité des mises à jour
- /healthz lit la vraie base et vérifie le planificateur (503 sinon).
- install.sh échoue si l'application ne répond pas correctement après le
  redémarrage (avant, ce contrôle ne bloquait rien).
- Mise à jour depuis la page : si l'installation échoue, la version
  précédente est réinstallée automatiquement depuis son archive. Effectif à
  partir de la mise à jour suivante (c'est le script de la 2.5 qui installe
  la 2.6).
- build.sh : fabrique l'archive seulement si tous les tests passent, puis la
  relit (syntaxe, version, fichiers interdits).
- RESTAURATION.md : instantané Proxmox avant mise à jour, retour à la base
  d'avant, restauration complète depuis PBS à tester sur un conteneur isolé.

### Stockage
- Deux garde-fous pour l'instance entière : STORAGE_TOTAL_MB (espace total
  des pièces jointes, désactivé par défaut) et MIN_FREE_DISK_MB (1 Go laissé
  libre sur le disque). Au-delà, les envois sont refusés avec un message
  clair.
- La page Candidatures affiche les totaux : comptes, pièces jointes, disque
  libre. Jamais le contenu d'un compte.

### Divers
- L'onglet court « Perso » (téléphone) devient « Activités » : il se
  confondait avec la catégorie Perso.
- Limites de tentatives : chaque compteur expire selon sa propre fenêtre.

### Tests
- 999 -> 1045 tests : section 115 (candidature, invitations, purge,
  traductions, /healthz, plafond de stockage).

## [2.5] - 2026-10-15

### En bref
- Toute l’interface est maintenant en français accentué : é, è, à, ç, ê…,
  apostrophes et guillemets « » typographiques, espaces insécables devant : ; ! ?
- L’installation corrige seule un ancien .env et crée ses dossiers avant de
  redémarrer le service (les deux pannes rencontrées en passant à la 2.4).

### Français accentué
- Nouveau catalogue app/locales/fr.json : les 918 textes de l’interface et
  des mails, accentués et relus un par un (les clés du code restent en ASCII).
- Mois (février, août, décembre), « 12 octobre à 14:30 », flux agenda
  (Durée estimée, Catégorie, Étapes), page hors ligne, raccourcis de
  l’application installée, modèle CSV d’import, mails d’administration et
  messages d’erreur SMTP.
- Le mail de rappel garde ses colonnes alignées.
- La version anglaise est inchangée (sauf deux « -- » devenus « — »).

### Installation
- Un .env existant qui pointe encore vers l’ancien emplacement de la base
  (avant data/) est corrigé automatiquement : DATABASE_URL et UPLOAD_DIR.
  Une SECRET_KEY absente ou d’exemple est régénérée.
- Les dossiers /var/lib/taskflow-update/request et /var/lib/taskflow-journal
  sont créés avant le redémarrage, et marqués facultatifs dans le service
  (« - ») : plus d’échec status=226/NAMESPACE.
- Un DELETION_LOG_PATH personnalisé est ajouté aux dossiers inscriptibles
  du service (fichier journal.conf).

### Sécurité - durcissements
- Limites par adresse : une IPv6 est comptée par bloc /64 et sous une forme
  unique (une même adresse ne peut plus passer pour plusieurs).
- Nouveau réglage facultatif TRUSTED_PROXIES : seule la machine indiquée
  (cloudflared, proxy) peut transmettre l’adresse du visiteur.
- Import : lecture arrêtée à 1000 tâches, 50 avertissements au plus, durées
  Todoist bornées, JSON cassé -> message clair au lieu d’une erreur.
- Pièces jointes : le quota est vérifié et écrit sous verrou, deux envois
  simultanés ne peuvent plus le dépasser.
- Flux agenda : un retour chariot isolé dans une note ne casse plus le fichier.

### Affichage
- Barre du haut sur ordinateur portable ou tablette (701 à 1360 px) : le menu
  ne passe plus sur une deuxième ligne cachée sous la page (à 1280 px,
  « Réglages » était inatteignable) ; libellés courts sous 1180 px.
- Téléphone : la liste des catégories ne déborde plus de l’écran, et un
  bouton « Se déconnecter » est ajouté dans Réglages > Compte (il n’y en
  avait pas au téléphone).

### Tests
- 963 -> 999 tests : section 113 (catalogue français : mêmes clés, variables
  et liens que l’anglais, typographie, pages, mails, scripts) et section 114
  (installation, adresses IP, import, agenda, affichage).

## [2.4] - 2026-10-13

### En bref
- Audit de securite (methode Cloudflare) : les points trouves sont corriges.
- Le plus important : un compte ne peut plus en ouvrir un autre via un vieux
  cookie, et l'application ne peut plus obtenir les droits root a l'installation.

### Securite - comptes et sessions
- Chaque compte recoit un secret de session tire au hasard, inscrit dans le
  cookie et verifie a chaque requete. Un ancien cookie (compte supprime dont
  le numero est redonne a un nouveau compte) ne peut plus ouvrir ce compte.
  Les comptes sont aussi crees en AUTOINCREMENT : un numero supprime n'est
  jamais reattribue. Les cookies d'avant la 2.4 demandent une reconnexion.
- Le lien de changement d'adresse est lie a l'etat du compte (mot de passe,
  generation des sessions) : il devient caduc apres un changement de mot de
  passe ou un « me deconnecter partout », et changer d'adresse deconnecte
  desormais les autres appareils.
- La bascule de langue (/lang) n'ecrit plus rien sur le compte avec un cookie
  revoque.
- Le role administrateur exige une adresse confirmee : on ne peut plus
  l'obtenir en s'inscrivant avec l'adresse ADMIN_EMAIL quand la verification
  est desactivee.

### Securite - installation (passage app -> root)
- install.sh : le code, le .venv et les scripts appartiennent a root ; le
  service n'ecrit que dans data/ (base et pieces jointes) et dans son .env,
  qu'il peut lire mais pas modifier. Le .venv est reconstruit a chaque
  installation. Une application compromise ne peut donc plus faire executer
  son code par root lors d'une mise a jour. La base et les pieces jointes
  sont deplacees dans data/ automatiquement a la mise a jour.
- Le service tourne avec ProtectSystem=strict et n'a plus que trois dossiers
  inscriptibles. send_changelog.py et les scripts d'administration se lancent
  en tant que service, plus en root.

### Securite - robustesse des traitements partages
- Un seul compte ne peut plus bloquer les rappels, le recap du matin ou la
  purge d'inactivite des autres : chaque compte est traite isolement, chaque
  envoi reussi est enregistre aussitot, et un en-tete de mail invalide donne
  un echec propre au lieu d'une exception.
- Les titres de taches sont ramenes a une seule ligne, les adresses sont
  validees a l'inscription et au changement, les rappels « X jours avant »
  et les echeances sont bornes (annees 2000-2100).
- L'analyse d'un fichier importe se fait hors de la boucle principale et est
  limitee a 10 par heure et par compte ; mail de test et renvoi de la
  presentation sont aussi limites.

### Securite - divers
- Le middleware CSRF refuse tout de suite une requete sans session ou dont le
  corps depasse la taille permise, sans le charger en memoire.
- La page d'erreur CSRF echappe l'adresse demandee.
- Le service refuse de demarrer si SECRET_KEY est absente ou laissee a sa
  valeur d'exemple. Plus de page /docs publique.
- Les pieces jointes servies interdisent tout script (CSP sandbox) ; leur nom
  est nettoye (ni dossier ni caractere de controle), dans l'export aussi.
- Les scripts feedback.py, delete_account.py et reapply_deletions.py
  affichent les textes saisis de facon sure (plus de sequences d'echappement
  de terminal). reapply_deletions.py ne supprime plus un compte recree apres
  la suppression journalisee.
- safe_redirect refuse aussi les antislashs et caracteres de controle.

### Tests
- 946 -> 963 tests : section 112 pour les correctifs ci-dessus, et section
  107 adaptee au nouveau modele de droits d'install.sh.

### Note
- Cette version remplace la 2.3 prevue (meme contenu, livree directement
  sous le numero 2.4).

## [2.2] - 2026-10-01

### En bref
- Taskflow en anglais : bouton FR / EN sur toutes les pages, connexion comprise.
- Onglet « Change log » dans les reglages, reserve a l'administrateur.

### Nouveau
- Interface entierement traduite en anglais : toutes les pages, la page de
  connexion, l'inscription, la confidentialite, la visite guidee, les
  messages d'erreur, les dates et les jours.
- Bouton FR / EN en haut de chaque page, et carte « Langue / Language » dans
  Reglages > Personnalisation. Le choix est garde dans un cookie, et sur le
  compte une fois connecte : il suit la personne sur tous ses appareils.
  Sans choix, la langue du navigateur decide (francais par defaut).
- Les mails partent dans la langue du compte : rappels, recap du matin,
  confirmation d'adresse, mot de passe oublie, avertissement d'inactivite.
- Ajout rapide en anglais : « Call the garage tomorrow at 2pm 30min #Work ».
- Nouveaux comptes en anglais : categories Work / Personal / Admin.
- Reglages > Change log (compte ADMIN_EMAIL seulement) : chaque version en
  une a trois lignes, detail complet depliable.

### Reste en francais
- Les mails envoyes a l'administrateur (nouveau compte, retours, journal
  des modifications), les messages du service de mise a jour et le contenu
  de ce journal.
- Le manifeste de l'application installee (nom des raccourcis).
- Ce que les utilisateurs ont ecrit eux-memes : titres, notes, categories.

### Technique
- Le texte francais sert de cle ; catalogue anglais dans app/locales/en.json.
- Nouvelle colonne users.lang (ajoutee au demarrage, « fr » pour les comptes
  existants).
- Confirmation de suppression du compte : SUPPRIMER ou DELETE.

## [2.1.1] - 2026-10-01

### En bref
- Numeros de version courts (v2.1, v2.2, v3.0) au lieu de la date.

### Changement
- Numerotation des versions : v2.1, v2.2, et v3.0 pour un gros changement,
  au lieu de la date (2026.09.30.2). Les versions passees sont renumerotees
  dans ce journal (v1.0 a v2.1) ; la date de chaque version y reste.
- Archives nommees taskflow-light-v2.1.1.tar.gz.
- Les anciens numeros deja enregistres sur le serveur (dernier mail de
  journal envoye, annonces publiees, archives deposees) sont reconnus : rien
  n'est renvoye ni repropose a tort.

### Installation
- Cette version s'installe a la main (bash install.sh) : le service de mise
  a jour deja en place ne reconnait que les anciens noms d'archive. Les
  suivantes repasseront par le bouton.

### Tests
- 904 -> 909 tests : ordre des versions (2.10 apres 2.9), traduction des
  anciens numeros, mail et panneau d'annonces sans doublon apres le
  changement, archives des deux formats reconnues par le service de mise
  a jour.

## [2.1] - 2026-09-30

### En bref
- Ajout rapide en une ligne : « Rappeler le garage demain 14h 30min #Perso ».
- Import de taches depuis un tableur, Todoist ou Google Tasks.
- Taskflow s'installe comme une application (telephone et ordinateur), avec raccourcis clavier.

### Nouveau
- Ajout rapide, sur le tableau de bord et la liste des taches : une ligne
  comme « Rappeler le garage demain a 14h 30min #Perso ! » cree la tache
  avec sa date, son heure, sa duree, sa categorie et sa priorite. Apercu en
  direct de ce qui est compris ; sans duree tapee, celle apprise pour la
  categorie est reprise.
- Import de taches (Taches > Importer, ou Reglages > Compte) : CSV d'un
  tableur (Excel en francais compris), export CSV de Todoist, Tasks.json de
  Google Tasks. Apercu avant import, avec ce qui n'a pas ete compris ; les
  taches terminees sont laissees de cote sauf demande. Modele CSV a
  telecharger. 2 Mo et 1000 taches par fichier.
- Taskflow s'installe comme une application sur telephone et ordinateur
  (Reglages > Personnalisation > Sur tes appareils) : icone sur l'ecran
  d'accueil, fenetre sans barre d'adresse, page « hors ligne » quand le
  reseau manque. Appui long sur l'icone : Nouvelle tache, Mes taches.
- Raccourcis clavier sur ordinateur : n nouvelle tache, / chercher,
  t tableau de bord, l liste, c calendrier, ? aide.

### Confidentialite
- L'application installee ne garde AUCUNE page sur l'appareil : seulement
  les styles, scripts, polices et icones. Rien de lisible ne reste apres la
  deconnexion.
- Les fichiers d'import attendent au plus une heure avant d'etre effaces,
  et partent avec le compte s'il est supprime.

### Correctifs
- La description de l'application (manifeste) parlait encore d'atelier,
  de commandes et de stock.
- Le tableau de bord et la liste des taches affichent maintenant les
  messages de confirmation.

### Tests
- 830 -> 904 tests (sections 108 a 110). Verifie dans un vrai navigateur :
  service worker actif, aucune page en cache, page hors ligne, raccourcis
  (et leur silence pendant une saisie), apercu de l'ajout rapide, brouillon
  intact malgre le rafraichissement automatique, import de bout en bout ;
  aucun blocage CSP.

## [2.0] - 2026-09-30

### En bref
- Mot de passe oublie, changement d'adresse mail et deconnexion des autres appareils.
- Mise a jour depuis l'interface, reservee a l'administrateur.
- Polices hebergees sur le serveur : plus aucune requete vers Google.

### Nouveau
- Mot de passe oublie : lien « Mot de passe oublie ? » sur la page de
  connexion. Un lien valable 1 heure part par mail, ne sert qu'une fois, et
  deconnecte tous les appareils du compte. La page repond la meme chose
  que l'adresse ait un compte ou non.
- Deconnecter ses autres appareils : bouton dans Reglages > Compte. Changer
  ou reinitialiser son mot de passe le fait aussi automatiquement.
- Changer son adresse mail depuis Reglages > Compte : lien de confirmation
  envoye a la nouvelle adresse (24 h), l'ancienne est prevenue du changement.
- Mise a jour depuis l'interface (compte ADMIN_EMAIL) : deposer l'archive
  dans /opt/taskflow/updates, puis Reglages > A propos > Mettre a jour.
  Suivi en direct, journal de l'installation, retour possible a l'une des 3
  dernieres versions.
- Les archives sont nommees avec leur version.

### Confidentialite
- Polices hebergees par l'application : plus aucune requete vers Google
  Fonts, donc plus d'adresse IP de visiteur transmise a Google.
- La page /confidentialite le precise : rien n'est charge depuis un autre site.

### Interface
- Page /support : meme barre fixe en haut que /confidentialite.
- Les pages publiques ont maintenant les memes polices que l'application.

### Correctifs
- Reglages : un mot de passe actuel faux ne changeait rien, mais la page
  affichait quand meme « enregistre ». Chaque cas a maintenant son message.
- reset_password.py deconnecte aussi tous les appareils du compte.

### Technique
- Commentaires des scripts de page retires de ce qui est envoye au
  navigateur (ils restent dans les gabarits).
- Service root taskflow-update (.path + .service) installe par install.sh ;
  l'application ne fait que deposer une demande. Dossier des archives
  modifiable par root seulement.
- Nouvelle colonne users.session_version (ajoutee au demarrage).

### Tests
- 754 -> 830 tests (sections 105 a 107), plus 16 verifications du service
  root sur de vraies archives : nom piege, archive renommee, archive non
  deposee par root, lien symbolique, archive etrangere, echec d'install.sh.
  Parcours verifies dans un vrai navigateur : mot de passe oublie de bout en
  bout, deconnexion des autres appareils, suivi d'une mise a jour ; polices
  chargees depuis le site, aucune requete vers Google, aucun blocage CSP.

## [1.2] - 2026-09-25

### En bref
- Panneau d'annonces : l'administrateur choisit les nouveautes montrees une fois aux utilisateurs.

### Nouveau
- Panneau /admin/annonces, reserve au compte ADMIN_EMAIL (lien dans
  Reglages > A propos, et dans le mail de chaque installation) : il liste
  les points du journal pas encore annonces, on coche ceux qui comptent,
  on les reformule, on publie.
- Les utilisateurs voient l'annonce une fois, en haut de la premiere page
  ouverte (« Salut, il y a du nouveau »), et la referment avec « Compris ».
  Suivi par compte : refermee sur le telephone, elle ne revient pas sur
  l'ordinateur. Plusieurs annonces manquees sont fondues en une seule.
- « Ignorer ces versions » pour une mise a jour sans rien de visible ;
  « Retirer » pour une annonce deja publiee. Nombre de comptes l'ayant vue.
- Les comptes crees apres une annonce ne la voient pas.

### Technique
- Nouvelle table announcements, colonne users.last_seen_announcement_id
  (ajoutees automatiquement au demarrage).
- Lecture du journal mise en commun (app/changelog.py) entre le mail
  d'installation et le panneau.

### Tests
- 723 -> 754 tests (section 104). Parcours complet verifie dans un vrai
  navigateur : publication par l'admin, bandeau cote utilisateur (ordinateur
  et telephone), fermeture, aucun blocage CSP.

## [1.1.3] - 2026-09-25

### En bref
- Les pages ne gardent plus l'ancien style apres une mise a jour.

### Correctifs
- Apres une mise a jour, les pages pouvaient s'afficher avec l'ANCIENNE
  feuille de style : Cloudflare et le navigateur gardaient /static/style.css
  en cache, sous une adresse qui ne changeait jamais. Symptome constate : la
  barre du haut de /confidentialite sans fond et qui ne restait pas fixe.
  Chaque fichier statique porte maintenant une empreinte de son contenu
  dans l'adresse (style.css?v=...) : une nouvelle version change l'adresse
  et force le rechargement.

### Tests
- 716 -> 723 tests (section 103).

## [1.1.2] - 2026-09-25

### En bref
- Corrige la boucle de rechargement de la page de bienvenue.

### Correctifs
- Boucle de rechargement infinie sur /welcome : « Faire la visite guidee »
  envoyait vers le tableau de bord, qui renvoyait vers /welcome tant que la
  presentation n'etait pas refermee, et la visite repartait vers le tableau
  de bord. La page rechargeait sans arret et plus rien n'etait cliquable.
  Present depuis l'ajout de la visite guidee, touchait tout compte neuf.
  - Le bouton referme maintenant la presentation cote serveur avant de
    lancer la visite (POST /onboarding/dismiss avec tour=1).
  - Garde-fou dans tour.js : si une page redirige ailleurs pendant la
    visite, celle-ci s'arrete au lieu d'insister.

### Tests
- 710 -> 716 tests (section 102). Visite complete verifiee dans un vrai
  navigateur : 11 etapes sur 5 pages.

## [1.1.1] - 2026-09-25

### En bref
- Lien « Acceder a l'application » fixe en haut de /confidentialite.
- Correctif de la limitation des tentatives apres un redemarrage.

### Interface
- Page /confidentialite : le lien « Acceder a l'application » passe du bas
  de la page a une barre en haut, qui reste visible pendant le defilement.

### Correctifs
- Limitation des tentatives : le premier menage des compteurs perimes
  pouvait attendre jusqu'a 5 minutes apres un redemarrage de la machine.

### Tests
- 706 -> 710 tests (section 101).

## [1.1] - 2026-09-24

### En bref
- Dependances a jour (failles connues corrigees).
- Limitation des tentatives de connexion et d'inscription, verification de l'adresse mail.
- Quota de pieces jointes et en-tetes de securite (CSP).

Securite de l'inscription ouverte, mises a jour des dependances, journal des
modifications.

### Dependances (failles connues corrigees)
- starlette 0.41.3 -> 1.7.0, python-multipart 0.0.20 -> 0.0.32,
  jinja2 3.1.5 -> 3.1.6 : failles publiees corrigees (pip-audit : 0 restante).
- fastapi 0.115.6 -> 0.141.1, uvicorn 0.34.0 -> 0.53.0, sqlalchemy 2.0.54,
  bcrypt 5.0.0, apscheduler 3.11.3, pydantic-settings 2.15.0.
- Starlette 1.x : les 19 appels TemplateResponse passes a la nouvelle forme.
- bcrypt 5 refuse les mots de passe de plus de 72 octets : ils sont tronques
  explicitement, comme le faisait bcrypt 4. Aucun compte existant n'est
  affecte.

### Limitation des tentatives (nouveau : app/ratelimit.py)
- Connexion : 5 echecs par compte / 15 min, 20 tentatives par IP / 15 min.
- Inscription : 5 par IP / heure. Renvoi du lien de confirmation : 3 / heure.
  Formulaire de retour : 5 / heure.
- Compteurs en memoire uniquement : aucune IP ecrite sur disque ni dans les
  sauvegardes.
- Adresse du visiteur : CF-Connecting-IP n'est cru que si la connexion vient
  d'une adresse interne (tunnel). Si l'adresse reelle est introuvable, les
  limites par IP se coupent et seules les limites par compte restent, pour
  qu'un visiteur ne bloque pas tout le monde.
- Diagnostic dans Reglages > A propos, visible du seul compte ADMIN_EMAIL.

### Verification de l'adresse mail (nouveau : app/verification.py)
- Lien signe envoye a l'inscription, valable 48 h (VERIFY_LINK_HOURS).
- Avant confirmation : seule une page d'attente est accessible, avec renvoi
  du lien. Le mail de bienvenue part apres la confirmation.
- Aucun rappel, recap ou avertissement vers une adresse non confirmee.
- Comptes non confirmes supprimes apres 7 jours (UNVERIFIED_DELETE_DAYS),
  inscrits au journal des suppressions avec le motif « non_confirme ».
- Migration : les comptes existants sont marques confirmes automatiquement.

### Quota de pieces jointes
- 200 Mo par compte par defaut (USER_QUOTA_MB, 0 = sans limite).
- Message distinct « fichier trop volumineux » / « espace plein ».
- Espace utilise affiche dans Reglages > Compte.

### En-tetes de securite (nouveau : app/security.py)
- Content-Security-Policy avec nonce par reponse, HSTS (si SECURE_COOKIES),
  X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, COOP.
- CSP_MODE=enforce|report|off pour diagnostiquer sans casser.
- Les 15 gestionnaires onclick/onsubmit des gabarits remplaces par des
  attributs data-* (nouveau : static/ui.js).
- Corrige : le nom d'une categorie, d'un champ ou d'une etape pouvait
  injecter du JavaScript dans la confirmation de suppression (portee limitee
  au compte lui-meme).

### Correctifs trouves en route
- La page de modification d'une tache n'affichait pas les messages : un
  fichier refuse (format, taille) disparaissait sans explication, et le
  message ressortait plus tard sur une autre page.

### Confidentialite
- La page /confidentialite declare les compteurs d'IP en memoire et la
  suppression des comptes non confirmes.

### Installation
- Corrige : un drop-in listen.conf cree par une ancienne installation
  remplacait ExecStart sans --no-access-log. Les URL du flux agenda (jeton
  compris) pouvaient donc encore etre journalisees. install.sh ajoute
  l'option si elle manque.
- CHANGELOG.md deploye dans /opt/taskflow, et envoye par mail a
  CHANGELOG_EMAIL a chaque installation (nouveau : send_changelog.py).

### Tests
- 616 -> 706 tests : sections 90 a 100 pour tout ce qui precede, avec la
  verification et la limitation reellement activees.

## [1.0] - 2026-09-24

### En bref
- Premiere version generique : taches, estimation qui apprend, rappels, planning.
- Page de bienvenue, visite guidee, theme sombre et couleurs d'accent.
- Page de confidentialite, export des donnees et purge des comptes dormants.

Version Light initiale, construite lors de la session de travail du 23 au
24 septembre 2026. Les modifications ci-dessous ne sont pas datees
individuellement : elles ont toutes ete livrees dans cette session.

### Base
- Version generique de Taskflow, sans la logique d'atelier (commandes,
  clients, materiaux, calepinage, routines, PDF) : environ 1 900 lignes et
  9 tables retirees.
- Options de categories generiques (Administratif, Maison, Rendez-vous,
  Loisir, Autre).

### Interface
- Page de bienvenue a la premiere connexion et visite guidee en 11 etapes.
- Theme sombre et 7 couleurs d'accent, enregistres par compte.
- Reglages en 4 onglets : Personnalisation, Notifications et agenda, Compte,
  A propos.
- Report d'une tache : +1 j dans la liste ; +1 j, +3 j, +1 semaine, +1 mois
  ou date libre dans le formulaire.
- Formulaire de retour avec avis a l'administrateur et conservation en base.
- Encart de soutien PayPal (paliers, PayPal.Me).
- Metadonnees de partage (apercu des liens).

### Protection des donnees
- Page publique /confidentialite : responsable, sous-traitants nommes,
  durees, droits, autorite de controle.
- Export des donnees en ZIP (donnees.json + fichiers joints).
- Journal des suppressions hors sauvegarde, et reapply_deletions.py pour
  rejouer les effacements apres une restauration.
- Purge des comptes dormants, toujours precedee d'un avertissement par mail.
- Avis d'inscription a l'administrateur sans adresse IP.
- Journal d'acces uvicorn coupe (--no-access-log) pour ne plus ecrire les
  jetons du flux agenda.
- Suppression d'une tache : ses fichiers joints sont aussi effaces du disque.

### Administration et robustesse
- Scripts reset_password.py et delete_account.py.
- Pages d'erreur CSRF distinguant « session absente » et « formulaire
  expire ».
- Cache-Control: no-store sur les pages HTML (Cloudflare ne met plus en cache
  les jetons CSRF).
- install.sh ne garde que les 2 dernieres copies de la base.
