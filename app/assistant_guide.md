# Guide d'utilisation de Taskflow

Taskflow est un gestionnaire de tâches en ligne. Chaque personne a son propre compte : personne ne voit les tâches des autres, sauf les tâches d'un projet partagé.
Ce qu'il apporte : il apprend combien de temps prennent tes tâches, il envoie des rappels par mail avant l'échéance, et il signale quand une journée est trop chargée.

## Les onglets (barre du haut)

- **Tableau de bord** : tâches en retard, tâches du jour, les 7 prochains jours, la charge de chaque journée, le temps restant par catégorie et la précision de tes estimations.
- **Tâches** : la liste complète, filtrable.
- **Calendrier** : le mois, avec une barre de charge par journée.
- **Activités** : ce qui occupe du temps sans être du travail (sport, coiffeur, rendez-vous).
- **Planning** : les journées qui débordent et des décalages proposés.
- **Projets** : les projets partagés avec d'autres comptes.
- **Réglages** : rappels, capacité, catégories, apparence, compte.

En haut de chaque page : un champ **Chercher**, le bouton **Nouvelle tâche** et le bouton **Quitter** (déconnexion).
Raccourcis clavier sur ordinateur : `n` nouvelle tâche, `/` chercher, `t` tableau de bord, `l` liste des tâches, `c` calendrier, `?` aide des raccourcis.

## Créer une tâche

### Méthode complète
1. Clique sur **Nouvelle tâche** (en haut à droite) ou appuie sur `n`.
2. Remplis l'**Intitulé** (obligatoire).
3. Choisis une **Catégorie** (facultatif) et, si la catégorie en demande, ses champs (type, quantité...).
4. Indique l'**Échéance** : date et heure.
5. Choisis la **Durée estimée** dans la liste, ou « Autre durée... » pour taper un nombre de minutes. La durée se pré-remplit toute seule quand la catégorie et le type ont déjà été utilisés.
6. « Plus d'options » ouvre : récurrence, rappels propres à la tâche, priorité (haute, normale, basse).
7. Clique sur **Créer la tâche**.

### Ajout rapide (une seule ligne)
Sur le Tableau de bord et la page Tâches, le champ **Ajout rapide** transforme une phrase en tâche. Exemple : `Rappeler le garage demain à 14h 30min #Perso !`
- Date : aujourd'hui, ce soir, demain, après-demain, lundi... dimanche, dans 3 jours, dans 2 semaines, semaine prochaine, le 12, 12/10, 12/10/2026.
- Heure : à 14h, à 14h30, vers 9h, 14:30. Sans heure, l'échéance est à 18h00 (« ce soir » = 19h00).
- Durée : 30min, 45 mn, 1h30, 2h.
- Catégorie : `#Perso` (créée si elle n'existe pas).
- Priorité : `!` ou `!!` = haute, `!bas` = basse.
Un aperçu montre ce qui a été compris avant de valider. Ce qui n'est pas reconnu reste dans le titre.

### Depuis le calendrier
Survole une case du Calendrier et clique sur **+** pour créer une tâche à cette date.

## Modifier, terminer, supprimer une tâche

- Clique sur une tâche pour ouvrir sa fiche, change ce que tu veux, puis **Enregistrer**.
- **État** : À faire, En cours, Terminée. Une tâche terminée peut être rouverte.
- **Repousser** : dans la fiche, choisis un nombre de jours et valide. L'échéance est décalée et les rappels repartent de la nouvelle date.
- **Supprimer la tâche** : en bas de la fiche. C'est définitif, il n'y a pas de corbeille.

### Étapes (sous-tâches)
Dans la fiche d'une tâche existante, section **Étapes** : colle une liste, une étape par ligne, puis **Ajouter**. Chaque étape se coche, se déplace (Monter / Descendre) ou se supprime.

### Pièces jointes
Dans la fiche d'une tâche existante, section **Pièces jointes** : JPG, PNG, WEBP, GIF, HEIC ou PDF, 10 Mo maximum par fichier. L'espace total par compte est limité (voir Réglages > Compte > Espace de stockage).

### Temps passé (chronomètre)
Dans la fiche d'une tâche, **Démarrer le chronomètre**. Il reste visible en haut de toutes les pages ; clique sur **Arrêter**. Tu peux aussi saisir la **Durée réelle** à la main. Le temps réel sert à améliorer les estimations suivantes.

### Récurrence
Dans « Plus d'options » > **Répéter** : choisis un rythme (ou « Autre... » pour tous les N jours). Compter « depuis l'échéance » garde un rythme régulier même en cas de retard ; « depuis la réalisation » respecte toujours l'intervalle. La tâche suivante est créée automatiquement quand tu termines celle-ci, avec les mêmes réglages et les mêmes étapes.

### Rappels d'une tâche
Par défaut, une tâche suit les rappels des Réglages. Dans « Plus d'options » > **Rappels**, choisis « Réglages propres à cette tâche » pour changer le premier rappel (jours avant), l'heure d'envoi et la relance.

## Retrouver ses tâches

- Page **Tâches** : filtres À faire, En cours, Terminées, Toutes, et filtre par catégorie. 50 tâches par page.
- **Chercher** (en haut, ou `/`) : cherche dans les intitulés, les notes et les types, y compris les tâches terminées. Deux caractères minimum.
- Sur le Tableau de bord, clique sur une journée de la barre de charge pour voir les tâches de ce jour.

## Charge, capacité et estimations

- **Capacité** : le temps de travail disponible par jour (Réglages > Rappels et capacité > Capacité quotidienne, en minutes) sur tes **jours travaillés**. Un jour non coché a une capacité nulle.
- **Charge** : la somme des durées estimées des tâches d'une journée. Une barre hachurée ou rouge = la charge dépasse la capacité.
- **Estimations** : Taskflow compare la durée estimée au temps réellement passé. « Précision de tes estimations » indique si tu sous-estimes ou sur-estimes. Un champ « Type » dans une catégorie permet d'apprendre séparément chaque type de travail ; un champ « Quantité » multiplie ce temps.

## Activités (temps hors travail)

1. Onglet **Activités** > **Nouvelle activité**.
2. Intitulé, type, début, durée.
3. Répétition : « Une seule fois » ou « Chaque semaine » (plusieurs jours possibles, fin de série facultative).
4. **Enregistrer**.
Une activité ne s'ajoute pas à la charge : elle **réduit la capacité** de la journée. Exemple : une journée de 6 h avec 1 h 30 de sport laisse 4 h 30 de travail.
Pour annuler une seule séance : **Sauter** (elle peut être rétablie). Supprimer l'activité efface toutes ses séances, sans toucher aux tâches.

## Planning (replanifier)

- Onglet **Planning** : choisis un horizon de 7, 21 ou 60 jours.
- Taskflow liste les journées en dépassement et propose des **décalages**. Rien ne bouge tant que tu n'as pas cliqué sur **Appliquer** (un par un ou tous).
- « **Je peux m'engager pour quand ?** » : indique la durée d'un nouveau travail, puis **Calculer** ; Taskflow donne le premier jour où il pourrait être fini.
- Les tâches en retard sont comptées sur aujourd'hui.

## Projets partagés

- Onglet **Projets** > **Nouveau projet** : nom du projet et ton nom dans ce projet.
- Dans le projet : **Ajouter une tâche** et choisir pour qui (« moi » ou un membre). La personne la reçoit dans ses tâches, avec ses rappels, et par mail si ce n'est pas toi.
- **Inviter** : adresse mail d'une personne qui a déjà un compte Taskflow. L'invitation est valable quelques jours ; elle apparaît dans l'onglet Projets de la personne invitée, qui choisit **Rejoindre le projet** ou **Refuser**.
- Les membres voient l'intitulé, l'échéance, la durée prévue et l'avancement des tâches du projet. Les notes, le temps passé et les fichiers restent privés. Les adresses mail ne sont pas affichées.
- **Confier à** : donne une tâche à un autre membre. **Retirer du projet** : supprime la tâche, y compris chez la personne qui l'avait.
- Réglages du projet : changer ton nom, renommer, supprimer le projet (chacun garde ses tâches), ou **Quitter le projet**.

### Budget et participants (dans un projet)
- Bouton **Budget et participants** dans la page du projet.
- **Tarifs** : nom et prix (ex. Adulte 1300, Adolescent 900), et la devise affichée.
- **Groupes** : une ligne par famille ou groupe d'amis, avec le nombre de personnes par tarif et le **responsable** qui encaisse. Taskflow calcule le dû, le payé et le reste.
- **Paiements** : ouvre un groupe, saisis le montant, la date et le moyen (espèces, virement, chèque...).
- **Tâche d'encaissement** : crée « Encaisser le reste de ... » chez le responsable ; elle se termine toute seule au dernier paiement.
- **Dépenses** : libellé, catégorie, prévu, réel, payée. Taskflow affiche le résultat prévu et le résultat à ce jour.
- **Télécharger en Excel** : export avec résumé, groupes, paiements et dépenses.
- Droits : tous les membres voient le budget ; le propriétaire modifie tout ; un membre gère les groupes dont il est responsable. Tarifs et dépenses : propriétaire seulement.

## Réglages

Les Réglages ont quatre sections : Personnalisation, Notifications et agenda, Compte, À propos.

- **Langue** : français ou anglais (interface et mails).
- **Apparence** : thème (clair, sombre, comme mon système) et couleur d'accent. Enregistré sur le compte, donc identique sur tous les appareils.
- **Catégories** : créer, renommer (l'historique est conservé), changer la couleur, supprimer (les tâches passent « sans catégorie »). Chaque catégorie peut avoir des **champs** demandés à la création d'une tâche.
- **Rappels par mail** : premier rappel (jours avant l'échéance, 0 = le jour même), heure d'envoi, relances. Les relances s'arrêtent 14 jours après l'échéance.
- **Récap du matin** : un mail par jour avec le retard, les tâches du jour, les activités et la charge. Aucun mail s'il n'y a rien à signaler.
- **Capacité quotidienne** et **Jours travaillés**.
- **Envoyer un mail de test** : vérifie que les mails arrivent.
- **Flux agenda (ICS)** : active le flux et copie l'adresse dans Google Agenda (« Autres agendas » > « + » > « À partir de l'URL »), Apple Calendrier, Thunderbird... Cette adresse est secrète, ne la partage pas. Google peut mettre plusieurs heures à se mettre à jour.
- **Adresse mail** : changement avec un lien de confirmation envoyé à la nouvelle adresse.
- **Mot de passe** : changer le mot de passe déconnecte les autres appareils.
- **Déconnecter mes autres appareils** : en cas de téléphone perdu ou de session oubliée.
- **Télécharger mes données** : archive ZIP de toutes tes données.
- **Importer des tâches** : depuis un fichier CSV (tableur, Todoist) ou JSON (Google Tasks), 2 Mo maximum. Un aperçu est montré avant toute création. Un modèle CSV est téléchargeable sur la page d'import.
- **Supprimer mon compte** : définitif, demande le mot de passe et de recopier SUPPRIMER. Télécharge tes données avant.
- **Revoir la présentation / Refaire la visite guidée**.
- **Un retour, une idée, un bug** : envoie un message à l'administrateur.

## Installer Taskflow sur un téléphone

- iPhone / iPad (Safari) : bouton **Partager**, puis **Sur l'écran d'accueil**.
- Android et ordinateur : menu du navigateur, puis **Installer l'application**.

## Mot de passe oublié

Sur la page de connexion, lien « mot de passe oublié » : un lien de réinitialisation est envoyé par mail.

## Ce que Taskflow ne fait pas

- Pas de notification autre que le mail (pas de SMS, pas de notification push).
- Pas de partage de tâches en dehors des projets partagés.
- Pas de corbeille : une suppression est définitive.
- Pas de restauration d'un compte supprimé.

## Pour l'administrateur uniquement (compte administrateur)

Visible seulement du compte administrateur, dans Réglages > À propos > Administration :
- **Mettre à jour** : installe une archive déposée dans le dossier des mises à jour du serveur.
- **Annoncer les nouveautés** : bandeau dans l'application et message à tous.
- **Candidatures** : accepter ou refuser les demandes d'accès, inviter directement une adresse, suspendre ou réactiver un compte.
- **Designer** : essayer des habillages visuels (onglet Designer).
- **Change log** : ce que chaque version a apporté.
