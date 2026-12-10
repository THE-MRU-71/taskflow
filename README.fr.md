# Taskflow

[English](README.md) · **Français**

Gestionnaire de taches auto-heberge, multi-comptes. Chaque personne a son
compte, ses taches, ses categories et son propre historique d'estimation.
Personne ne voit les taches de personne.

Ce qu'il apporte par rapport a une liste de courses :

- il **apprend combien de temps prennent tes taches** et pre-remplit la duree
  la fois suivante ;
- il **envoie des rappels par mail** avant l'echeance, sur l'adresse de
  connexion du compte ;
- il **dit quand la semaine ne tient pas debout**, et propose des decalages.

<p align="center">
  <img src="docs/screenshots/preview.gif" alt="Apercu de Taskflow : tableau de bord, fiche tache, planning, calendrier" width="900">
</p>

| Tableau de bord | Fiche tache |
|---|---|
| ![Tableau de bord](docs/screenshots/dashboard.png) | ![Fiche tache](docs/screenshots/task.png) |
| **Planning** | **Calendrier** |
| ![Planning](docs/screenshots/planning.png) | ![Calendrier](docs/screenshots/calendar.png) |

> Captures realisees sur une instance de demonstration avec des donnees
> fictives, interface en anglais. L'interface existe en francais et en
> anglais (bascule FR / EN en haut de chaque page).

---

## Tour des fonctions

Six onglets, pas un de plus.

| Onglet | A quoi il sert |
|---|---|
| **Tableau de bord** | Ce qui est en retard, ce qui tombe aujourd'hui, la charge des 7 prochains jours, ton biais d'estimation |
| **Taches** | La liste complete, filtrable par etat et par journee, paginee a 50 lignes |
| **Calendrier** | Le mois, avec une barre de charge par journee |
| **Activites** | Ce qui occupe sans etre du travail : sport, rendez-vous, cours |
| **Planning** | Les journees en depassement, et des decalages concrets a valider |
| **Reglages** | Rappels, recap du matin, capacite, jours travailles, conges et jours feries, categories, flux agenda, mot de passe |

Une barre de recherche est presente en haut de chaque page, et le chronometre
en cours reste visible d'une page a l'autre.

### Ce qu'une tache peut porter

| Element | Detail |
|---|---|
| Categorie et champs libres | Chaque categorie peut demander ses propres informations (type, quantite, note) |
| Echeance | Date **et** heure |
| Duree estimee | Pastilles en un clic ou valeur libre, pre-remplie par l'historique |
| Duree reelle | Chronometree, ou saisie a la main |
| Priorite | Haute, normale, basse -- utilisee par la replanification |
| Etapes | Une liste a cocher, collable d'un bloc |
| Pieces jointes | JPG, PNG, WEBP, GIF, HEIC, PDF, 10 Mo par fichier |
| Rappels | Ceux du compte, ou des reglages propres a cette tache |
| Recurrence | Se recree toute seule une fois terminee |

### Ce qui n'existe pas

Pas de partage de taches entre comptes, pas de notification autre que le
mail. L'administration dans l'interface se limite au compte ADMIN_EMAIL :
annonces de nouveautes et bouton de mise a jour (Reglages > A propos).

---

## Configuration requise

Taskflow est leger : un processus Python et un fichier SQLite, pas de
serveur de base de donnees a part. Un petit conteneur LXC suffit pour
l'essayer.

| | Minimum | Recommande |
|---|---|---|
| **CPU** | 1 vCPU | 1 vCPU |
| **RAM** | 512 Mo | 1 Go |
| **Disque** | 4 Go | 4 Go + 200 Mo par compte qui joint des fichiers |
| **Systeme** | Debian 12 ou 13, Python 3.11 ou plus recent | Debian 13 dans un conteneur LXC (Proxmox) |

D'ou viennent ces chiffres :

- **RAM** : le service en marche utilise environ 100 Mo. La marge sert a
  l'installation et aux mises a jour, qui telechargent et construisent
  l'environnement Python.
- **Disque** : l'application et son environnement Python prennent environ
  70 Mo, et la base reste petite (quelques centaines de Ko pour un compte
  actif). Ce qui grossit, ce sont les **pieces jointes** : jusqu'a 200 Mo
  par compte par defaut (`USER_QUOTA_MB` dans `.env`). Compte aussi les
  copies de la base gardees a chaque mise a jour (les 2 dernieres) et tes
  propres sauvegardes si elles restent dans le conteneur.
- **Python** : les bibliotheques demandent 3.10 ou plus ; la suite de tests
  passe en 3.11 (Debian 12) et en 3.13 (Debian 13). Le script Proxmox
  installe son propre Python 3.13.

Reseau :

| Sens | Pour quoi |
|---|---|
| Entrant, port **8000** | L'interface web (ou 80/443 derriere un reverse proxy, voir [HTTPS](#9-https)) |
| Sortant, HTTPS | Installation et mises a jour : paquets Debian, paquets Python (PyPI), releases GitHub |
| Sortant, SMTP (587 ou 465) | Rappels et mails des comptes, si un serveur d'envoi est configure |

N'importe quel navigateur recent convient, sur ordinateur ou telephone.

---

## Installation sur Proxmox en une commande

Dans le shell de l'hote Proxmox (noeud > Shell) :

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/THE-MRU-71/taskflow/main/ct/taskflow.sh)"
```

Le script cree un conteneur LXC Debian 13, y installe Taskflow et affiche
l'adresse a ouvrir (`http://IP:8000`). Il utilise le moteur des
[Proxmox VE Helper-Scripts](https://community-scripts.org) : memes menus,
memes options avancees (ID, RAM, reseau...).

Ensuite :

1. Ouvre l'adresse tout de suite : sur une instance neuve, le premier
   compte s'inscrit librement.
2. Au premier lancement, une page demande le serveur d'envoi (SMTP),
   l'expediteur et l'adresse de l'administrateur, avec un bouton pour
   envoyer un mail de test. Tu peux passer l'etape. Cree ensuite ton compte
   avec l'adresse de l'administrateur : il devient le compte admin. Les
   autres reglages sont dans `/opt/taskflow/.env` (decrits dans
   `.env.example`).
3. Pour mettre a jour plus tard, tape `update` dans la console du conteneur :
   la derniere release GitHub est installee, la base et le `.env` sont gardes.

Le service tourne en root dans le conteneur (le conteneur sert d'isolation),
avec le meme verrouillage systemd que l'installation manuelle : il ne peut
ecrire que dans `/opt/taskflow/data` et le journal des suppressions. Le
bouton « Mettre a jour » de l'interface n'est pas installe par ce script ;
il reste disponible avec l'installation manuelle ci-dessous.

---

## Installation manuelle (archive)

Copie l'archive dans le conteneur, decompresse, lance le script :

```bash
tar xzf taskflow.tar.gz
cd taskflow
bash install.sh
```

`tar xzf` : `x` extrait, `z` decompresse le gzip, `f` designe le fichier.

Le script fait tout : paquets systeme, fuseau horaire, compte de service,
environnement Python, generation de la cle de session, unite systemd,
demarrage et controle. Il affiche l'adresse a ouvrir a la fin.

Relancable sans risque : il ne touche pas a un `.env` deja present ni a la base
existante. C'est donc aussi la commande de mise a jour.

---

## 1. Preparer le conteneur LXC

Depuis le **shell du noeud Proxmox** :

Trouve le nom exact du modele Debian 13, et telecharge-le si besoin :

```bash
pveam update
pveam available --section system | grep debian-13
pveam download local debian-13-standard_13.X-Y_amd64.tar.zst   # nom affiche par la commande precedente
```

`pveam update` rafraichit la liste des modeles, `pveam available` les
affiche, `pveam download local ...` range celui choisi dans le stockage
`local`. Cree ensuite le conteneur avec ce meme nom :

```bash
pct create 121 local:vztmpl/debian-13-standard_13.X-Y_amd64.tar.zst \
  --hostname taskflow \
  --cores 1 --memory 1024 --swap 512 \
  --rootfs local-lvm:4 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --unprivileged 1 --features nesting=1 \
  --onboot 1
pct start 121
pct enter 121
```

| Option | Ce qu'elle fait |
|---|---|
| `121` | ID du conteneur, a adapter s'il est deja pris |
| `--memory 1024` | 1 Go : le service utilise environ 100 Mo, le reste sert aux installations et mises a jour (512 Mo fonctionnent) |
| `--rootfs local-lvm:4` | Disque de 4 Go ; ajoute 200 Mo par compte qui joint des fichiers, voir [Configuration requise](#configuration-requise) |
| `--unprivileged 1` | Conteneur non privilegie : plus sur, l'app n'a pas besoin de plus |
| `--onboot 1` | Le conteneur redemarre avec l'hote |
| `pct enter 121` | Ouvre un shell root dans le conteneur |

---

## 2. Installer les dependances systeme

```bash
apt update && apt upgrade -y
apt install -y python3 python3-venv python3-pip sqlite3
timedatectl set-timezone Europe/Paris   # ton fuseau
```

`timedatectl` est important : les echeances sont stockees en heure locale du
serveur. Si le conteneur reste en UTC, les rappels partent decales d'autant
que ton fuseau.

---

## 3. Deployer l'application

```bash
adduser --system --group --home /opt/taskflow taskflow
```

Cree un utilisateur de service sans mot de passe ni shell de connexion : si
l'app est compromise, l'attaquant n'a que les droits de ce compte.

```bash
cd /opt/taskflow
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p data/uploads
chown -R taskflow:taskflow /opt/taskflow
```

| Commande | Ce qu'elle fait |
|---|---|
| `python3 -m venv .venv` | Environnement Python isole, pour ne pas polluer le Python de Debian |
| `pip install -r requirements.txt` | Installe les bibliotheques **dans cet environnement** |
| `mkdir -p data/uploads` | Cree le dossier de la base et des pieces jointes : c'est le seul endroit ou le service a le droit d'ecrire |
| `chown -R` | Donne le dossier au compte de service, sinon il ne peut pas ecrire la base |

---

## 4. Configurer

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
nano .env
```

Dans `.env`, range la base et les pieces jointes dans `data/`, le seul
dossier ou le service peut ecrire (l'unite systemd verrouille le reste) :

```
DATABASE_URL=sqlite:///./data/taskflow.db
UPLOAD_DIR=./data/uploads
```

La deuxieme commande genere une cle aleatoire : colle-la dans `SECRET_KEY`.
Cette cle signe les cookies de session -- si elle est faible ou publique,
n'importe qui peut se forger une session valide.

Renseigne `BASE_URL` avec l'adresse **publique** du service. Elle sert deux
fois : dans les liens des mails de rappel, et dans l'adresse du flux agenda
affichee dans les reglages. Une valeur fausse donne un flux que les agendas
n'arrivent jamais a joindre.

Le script d'installation ne remplace `BASE_URL` par l'IP locale que si le
fichier porte encore l'adresse d'exemple (`mondomaine.tld`). Une adresse
publique deja renseignee est conservee.

`SECURE_COOKIES` vaut `false` dans le modele, pour qu'une premiere connexion
en http (IP locale) fonctionne. Des que le service repond en https, passe-le a
`true`. L'inverse ne marche pas : a `true` sur une adresse http, le navigateur
refuse de poser le cookie et la connexion devient impossible.

---

## 5. Lancer en service

```bash
cp /opt/taskflow/taskflow.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now taskflow
systemctl status taskflow
```

| Commande | Ce qu'elle fait |
|---|---|
| `daemon-reload` | Relit les fichiers d'unite, obligatoire apres toute modification |
| `enable --now` | `enable` = demarrage au boot, `--now` = demarre aussi tout de suite |
| `status` | Doit afficher `active (running)` |

Suivre les logs en direct :

```bash
journalctl -u taskflow -f
```

`-u` filtre sur l'unite, `-f` suit le flux comme `tail -f`.

---

## 6. Ouvrir les comptes

Depuis la 2.6, l'entree se regle avec `REGISTRATION_MODE` dans `.env` :

| Valeur | Ce qui se passe |
|---|---|
| `candidature` (defaut) | La page de connexion propose « Demander un acces ». La personne remplit un court formulaire (prenom, activite, ce qu'elle veut organiser, outil actuel, comment elle a connu Taskflow), confirme son adresse, puis l'administrateur accepte ou refuse dans **Reglages > A propos > Candidatures**. Acceptee, elle recoit une invitation valable 7 jours pour choisir son mot de passe. |
| `open` | N'importe qui cree son compte (ancien comportement). |
| `closed` | Plus aucune entree, sauf invitation directe de l'administrateur. |

Le mode candidature demande `ADMIN_EMAIL` (sinon il se comporte comme
`closed`). Sur une instance neuve, le premier compte s'inscrit librement :
c'est celui de l'administrateur.

```bash
nano /opt/taskflow/.env     # REGISTRATION_MODE=candidature et ADMIN_EMAIL=ton@adresse
systemctl restart taskflow
```

Depuis la page Candidatures, l'administrateur peut aussi **inviter
directement** une adresse, renvoyer ou annuler une invitation. La page ne
montre que les demandes et des totaux (comptes, espace utilise, disque
libre), jamais le contenu d'un compte.

Donnees des demandes : aucune adresse IP ; une demande non confirmee est
effacee apres 48 h, une demande refusee ou une invitation inutilisee apres
30 jours, une demande acceptee des que le compte est cree.

L'ancien `ALLOW_REGISTRATION=false` ferme toujours tout.

Depuis la 2.7 : un mail te rappelle les demandes qui attendent depuis plus
de 3 jours (`CANDIDATURE_REMIND_DAYS`), et les personnes qui l'ont accepte
recoivent 21 jours apres leur inscription un mail de trois questions
(`FEEDBACK_AFTER_DAYS`). La page Candidatures permet aussi de suspendre un
compte (adresse saisie a la main) et d'ajouter une note privee a une demande.

### Savoir qui s'inscrit

Il n'y a pas de compte administrateur dans l'interface : personne ne voit la
liste des comptes depuis le navigateur, pas meme toi. Pour suivre les
inscriptions, renseigne dans `.env` :

```
ADMIN_EMAIL=toi@exemple.com
```

Tu recois alors un mail a chaque creation de compte : adresse inscrite,
heure, origine de la connexion, nombre total de comptes, et la commande a
lancer pour supprimer ce compte si l'inscription n'etait pas attendue.

L'origine est l'adresse IP vue par le service. Derriere un tunnel ou un
reverse proxy, c'est celle du proxy si l'en-tete `X-Forwarded-For` n'est pas
transmis : un indice, pas une preuve.

Pour voir la liste a tout moment, depuis le serveur :

```bash
cd /opt/taskflow && .venv/bin/python delete_account.py
```

Sans argument, le script affiche les comptes avec leur date de creation et
leur nombre de taches, sans rien supprimer.

### Supprimer un compte toi-meme

L'interface propose a chacun de supprimer son propre compte. Pour l'autre cas
-- personne injoignable, inscription non souhaitee, compte de test :

```bash
cd /opt/taskflow
.venv/bin/python delete_account.py adresse@exemple.com
```

Le script affiche ce que contient le compte et demande de recopier l'adresse
avant d'agir. Il efface aussi les pieces jointes sur le disque, que la
cascade SQL laisserait derriere elle.

Fais une copie de la base avant si le moindre doute subsiste :

```bash
sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/avant-suppression.db"
```

### Mot de passe oublie

Chacun le reinitialise seul : lien « Mot de passe oublie ? » sur la page de
connexion. Un lien valable 1 heure part par mail ; il ne sert qu'une fois, et
son utilisation deconnecte tous les appareils du compte. La page repond la
meme chose que l'adresse ait un compte ou non : elle ne revele pas qui est
inscrit.

Si la personne n'a plus acces a sa boite mail (ou si le SMTP est en panne),
reinitialise-le toi-meme depuis le serveur, apres avoir verifie de vive voix
que la demande vient bien d'elle :

```bash
cd /opt/taskflow
runuser -u taskflow -- .venv/bin/python reset_password.py adresse@exemple.com
```

Le script demande le nouveau mot de passe deux fois, sans l'afficher, et
deconnecte tous les appareils du compte. Sans argument, il liste les comptes.
`runuser -u taskflow` le fait tourner sous l'utilisateur du service : lance
en root, il pourrait creer des fichiers de base que le service ne peut plus
modifier.

Transmets le mot de passe par un canal separe et demande a la personne de le
changer depuis **Reglages > Compte** des sa connexion.

### Ce que recoit un nouveau compte

Trois categories, chacune avec un champ « Type » et cinq options
volontairement larges :

| Categorie | Options du type |
|---|---|
| **Travail** | Reunion, Projet, Suivi client, Redaction, Autre |
| **Personnelle** | Maison, Rendez-vous, Famille, Loisirs, Autre |
| **Administratif** | Factures, Impots, Banque, Assurances, Autre |

Un compte cree en anglais recoit Work, Personal et Administrative, avec les
memes options en anglais. Les types sont ce dont l'estimation apprend :
autant les adapter a son propre travail. Tout est modifiable depuis les
reglages du compte. Les comptes existants gardent leurs categories. Les modeles sont dans `app/models.py`,
constante `DEFAULT_FIELDS`.

---

### Connexion avec Google (facultatif, 3.6)

Un bouton « Continuer avec Google » sur la page de connexion. Taskflow ne
recoit que l'adresse, le prenom et l'identifiant du compte Google : aucun
acces aux mails, fichiers ou agenda, et aucun jeton n'est garde.

**1. Creer le client OAuth chez Google** (gratuit) :

1. https://console.cloud.google.com : creer un projet (ex. « Taskflow »).
2. *API et services > Ecran de consentement OAuth* (« Google Auth Platform ») :
   type **Externe**, nom de l'application « Taskflow », adresse d'assistance,
   ton domaine, liens vers `https://taskflow.mondomaine.tld/confidentialite`.
   Portees : seulement `openid`, `email`, `profile` (aucune verification Google
   n'est necessaire pour celles-la). Passer l'application **en production**,
   sinon seuls les comptes « testeurs » peuvent se connecter.
3. *Identifiants > Creer des identifiants > ID client OAuth* :
   type **Application Web**, URI de redirection autorise :
   `https://taskflow.mondomaine.tld/auth/google/retour` (exactement, sans `/` final).
4. Copier l'**ID client** et le **code secret**.

**2. Les mettre dans `/opt/taskflow/.env`** puis redemarrer :

    GOOGLE_CLIENT_ID=1234567890-xxxx.apps.googleusercontent.com
    GOOGLE_CLIENT_SECRET=GOCSPX-xxxx
    systemctl restart taskflow

**3. Le logo** : les regles de marque de Google imposent leur « G » officiel.
Le telecharger depuis https://developers.google.com/identity/branding-guidelines
(SVG) et le poser en `app/static/img/google-g.svg`. Sans ce fichier, le bouton
s'affiche sans logo.

**4. Pare-feu** : le serveur appelle `https://oauth2.googleapis.com` (port 443
sortant) pour verifier chaque connexion.

Ce que fait le bouton :

- compte Google deja relie : connexion directe ;
- compte Taskflow avec la meme adresse, confirmee des deux cotes : les deux
  sont relies automatiquement, et un mail previent le titulaire ;
- compte Taskflow jamais confirme avec cette adresse : refus (quelqu'un a pu
  le creer avec l'adresse d'un autre) ; « Mot de passe oublie » d'abord ;
- aucun compte, mode `candidature` : formulaire de demande avec l'adresse
  deja verifiee (pas de lien de confirmation). Tant que la demande n'est pas
  traitee, le bouton affiche « ta demande attend d'etre validee ». Une fois
  acceptee, le bouton cree et ouvre le compte directement ;
- un compte cree ainsi n'a pas de mot de passe : Reglages > Mot de passe >
  « Recevoir le lien ». Google ne peut pas etre delie avant.

## 7. Configurer les mails

**Depuis le navigateur (3.9.0).** Sur une instance neuve, tant qu'aucun
compte n'existe et que `SMTP_HOST` est vide, la page de connexion ouvre
d'abord *Premier lancement : envoi des mails* : serveur SMTP, port,
securite (STARTTLS, SSL/TLS ou aucune), identifiant, mot de passe,
expediteur et destinataire des avis (`ADMIN_EMAIL`). « Enregistrer et
envoyer un test » montre la cause exacte d'un echec. « Passer cette etape »
laisse les mails dans les logs.

Plus tard, le compte administrateur y revient par *Reglages > A propos >
Envoi des mails*, en redonnant son mot de passe Taskflow (changer de serveur
d'envoi detourne tous les mails, liens de mot de passe compris : une session
volee ne doit pas suffire). Les valeurs sont gardees dans
`data/mail-config.json` (droits 600) et **priment sur `.env`** ; le bouton
« Revenir aux valeurs du .env » efface ce fichier. Aucun redemarrage n'est
necessaire.

**Ou dans `.env`**, comme avant. Un seul compte d'envoi pour toute l'instance :

```
SMTP_HOST=mail.exemple.tld
SMTP_PORT=587
SMTP_USER=notif@exemple.tld
SMTP_PASSWORD=...
SMTP_FROM=Taskflow <notif@exemple.tld>
SMTP_STARTTLS=true
```

Puis `systemctl restart taskflow`.

**Ces valeurs ne sont visibles nulle part dans l'interface.** Les utilisateurs
voient un bouton « Envoyer un mail de test » et le resultat en clair
(« envoye » / « echec, previens l'administrateur »), rien de plus. La cause
exacte d'un echec -- serveur, identifiant, port, TLS -- part dans les logs :

```bash
journalctl -u taskflow -n 50 --no-pager | grep -i mail
```

**Piege le plus courant** : modifier `.env` sans relancer le service. Les
valeurs sont lues au demarrage.

Tant que `SMTP_HOST` est vide, les rappels sont ecrits dans les logs au lieu
d'etre envoyes. Pratique pour tester l'installation sans serveur mail.

### A surveiller

Tous les mails partent de **ton** adresse d'envoi. Si le nombre de comptes
grandit, surveille le volume et la reputation de cet expediteur : un rappel
qui atterrit systematiquement dans les indesirables ne sert a rien.

---

## 8. Sauvegarde

Deux choses a sauvegarder : la base, et le dossier des pieces jointes. La base
ne contient que les noms des fichiers, pas leur contenu.

```bash
sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/taskflow-$(date +%F).db"
tar -czf /root/taskflow-uploads-$(date +%F).tar.gz -C /opt/taskflow/data uploads
```

`.backup` fait une copie coherente meme pendant que l'app ecrit, contrairement
a un simple `cp`. En cron quotidien :

```bash
cat > /etc/cron.d/taskflow-backup <<'CRON'
0 3 * * * root sqlite3 /opt/taskflow/data/taskflow.db ".backup /root/backups/taskflow-$(date +\%F).db"
5 3 * * * root tar -czf /root/backups/uploads-$(date +\%F).tar.gz -C /opt/taskflow/data uploads
CRON
```

Une base restauree sans son dossier `uploads` reste utilisable : les taches
sont intactes, seules les vignettes affichent un fichier introuvable.

---

## 9. HTTPS

Des que l'instance sort du reseau local, il faut du HTTPS : sinon les mots de
passe de tous les comptes circulent en clair.

Deux approches. **Cloudflare Tunnel** : rien a ouvrir sur le routeur, le
certificat est gere. Ou **nginx + certbot** :

```nginx
server {
    listen 80;
    server_name taskflow.mondomaine.tld;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
ln -s /etc/nginx/sites-available/taskflow /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx
```

`nginx -t` teste la syntaxe avant de recharger : ca evite de couper le service
avec une faute de frappe.

Une fois le HTTPS en place, passe `SECURE_COOKIES=true` dans `.env`. **Pas
avant** : sur une instance en HTTP, le navigateur refuse de poser le cookie et
plus personne ne peut se connecter.

---

## Mettre a jour

**Depuis l'interface (3.9.0).** *Reglages > A propos > Mettre a jour* (compte
administrateur) affiche la derniere release GitHub du depot `UPDATE_REPO` et
l'installe en un clic. Le telechargement est fait par le service root
`taskflow-update`, pas par l'application : elle ne transmet qu'un numero de
version. L'empreinte sha256 publiee avec la release est verifiee, puis
l'archive suit le meme chemin qu'une archive deposee par `scp` (retour
automatique a la version precedente si la nouvelle ne demarre pas). La
verification se fait toutes les `UPDATE_CHECK_HOURS` heures, ou avec
« Verifier maintenant ».

Installation faite avec le script Proxmox : tape `update` dans la console du
conteneur (le bouton n'y est pas installe).

**Publier une release** (mainteneur) :

```bash
bash build.sh        # tests, puis dist/taskflow-vX.Y.Z.tar.gz et son .sha256
git push
gh release create vX.Y.Z dist/taskflow-vX.Y.Z.tar.gz dist/taskflow-vX.Y.Z.tar.gz.sha256 \
   --title vX.Y.Z --notes "..."
```

L'etiquette (`vX.Y.Z`), le nom de l'archive et la version en tete de
`CHANGELOG.md` doivent concorder : le service refuse une archive dont le
journal annonce une autre version.

**Tester avec un depot prive.** Cree un jeton GitHub *fine-grained* limite au
depot, permission *Contents : Read-only*, puis dans le `.env` de l'instance
de test : `UPDATE_REPO=proprietaire/depot` et `UPDATE_GITHUB_TOKEN=...`,
et `systemctl restart taskflow`. Le jeton n'est envoye qu'a l'API GitHub,
jamais au stockage vers lequel elle redirige le telechargement.

**A la main**, comme avant :

```bash
# depuis le dossier decompresse de la nouvelle version
bash install.sh
```

Le script sauvegarde la base dans
`/opt/taskflow/data/taskflow.db.avant-AAAAMMJJ-HHMMSS`, remplace `app/`, conserve
le `.env`, et relance le service. Au demarrage, l'application ajoute d'elle-
meme les colonnes et tables manquantes (`app/db.py`, fonction `_migrate`).

Retour arriere :

```bash
systemctl stop taskflow
cd /opt/taskflow/data
ls -1t taskflow.db.avant-*                          # la plus recente en premier
cp taskflow.db.avant-AAAAMMJJ-HHMMSS taskflow.db
rm -f taskflow.db-wal taskflow.db-shm               # journaux SQLite de la base remplacee
chown taskflow:taskflow taskflow.db
systemctl start taskflow
```

Les deux fichiers du `rm` sont les journaux de travail de SQLite : laisses
en place, ils seraient rejoues par-dessus la copie restauree. `chown` rend
le fichier au compte de service. Le detail est dans `RESTAURATION.md`.

### Journal des modifications

Chaque installation deploie `CHANGELOG.md` dans `/opt/taskflow` et envoie par
mail, a l'adresse `CHANGELOG_EMAIL` du `.env`, les versions nouvelles depuis
la precedente. Le premier envoi contient tout l'historique. L'envoi passe par
le serveur SMTP deja configure pour les rappels ; s'il echoue, il repart a la
prochaine installation.

```bash
cd /opt/taskflow
.venv/bin/python send_changelog.py --dry-run   # voir sans envoyer
.venv/bin/python send_changelog.py --all       # renvoyer tout l'historique
```

## Protection de l'inscription ouverte

Reglages dans `.env` (voir `.env.example` pour le detail) :

- `REQUIRE_EMAIL_VERIFICATION=true` : lien de confirmation a l'inscription.
  Sans SMTP configure, le lien est ecrit dans `journalctl -u taskflow`.
  Un compte jamais confirme est supprime apres `UNVERIFIED_DELETE_DAYS` jours.
- `RATE_LIMIT_ENABLED=true` : limite les tentatives de connexion,
  d'inscription et d'envoi de mails. Compteurs en memoire uniquement.
- `USER_QUOTA_MB=200` : espace total de pieces jointes par compte.
- `CSP_MODE=enforce` : si une page se comporte mal apres une mise a jour,
  passe a `report`, redemarre, et regarde la console du navigateur (F12) :
  chaque blocage y est decrit.

### Verifier ce que Taskflow voit de l'adresse des visiteurs

Connecte-toi avec le compte `ADMIN_EMAIL` depuis Internet (4G par exemple,
pas depuis ton LAN), puis ouvre **Reglages > A propos**. Le bloc
« Diagnostic » affiche l'adresse retenue et son origine. Si c'est ton IP
publique, tout est en place. Si c'est une adresse en 10.x, 172.16-31.x,
192.168.x ou 127.x, Taskflow ne voit que le tunnel : la protection des
comptes fonctionne quand meme, mais pas la limite d'inscriptions par
adresse.

---

## Premiere connexion

Un compte qui n'a jamais ferme la presentation est redirige vers **/welcome**
au lieu du tableau de bord. La raison est simple : le tableau de bord d'un
compte neuf n'affiche que des zeros, et une explication coincee entre des
cartes vides donne l'impression que rien ne fonctionne.

Depuis cette page, deux chemins : lire, ou lancer la **visite guidee**.

### La visite guidee

Onze etapes qui traversent le tableau de bord, le formulaire de tache, les
activites, le planning et les reglages. Un projecteur met en avant l'element
dont on parle, une bulle l'explique, et la visite change de page toute seule.
Elle s'interrompt a tout moment et se relance depuis **Reglages > Refaire la
visite guidee**.

Deux points techniques a connaitre avant d'y toucher
(`app/static/tour.js`) :

- **la progression vit dans localStorage**, pas en memoire. Chaque changement
  de page recharge la fenetre, et tout etat en memoire disparaitrait avec
  elle ;
- **les etapes designent leur cible par `data-tour`**, jamais par une classe
  CSS. Une classe change au premier remaniement visuel, et la visite
  pointerait le vide sans que personne ne s'en apercoive. La suite de tests
  verifie que chaque etape declaree trouve bien son ancrage dans les
  gabarits : deplacer un bloc sans son attribut fait echouer les tests.

Une etape dont la cible est absente est sautee plutot que bloquante.



Un compte tout juste cree recoit deux choses :

- un **mail de bienvenue** sur son adresse de connexion, qui resume ce que
  fait l'outil. Il sert aussi de test : s'il arrive, les rappels arriveront ;
- une **presentation sur le tableau de bord**, qui se referme d'un bouton et
  se rappelle depuis **Reglages > Presentation de l'outil**.

Le contenu des deux vit au meme endroit (`app/welcome.py`, constantes
`FEATURES` et `FIRST_STEPS`) : deux redactions separees divergeraient a la
premiere modification. C'est la qu'on ajoute une ligne si une fonction
nouvelle merite d'etre annoncee.

Le mail part **en tache de fond**, une dizaine de secondes apres l'inscription
(`WELCOME_DELAY_SECONDS` dans `.env`, 0 pour partir tout de suite). Deux
raisons a ce detour :

- la page d'accueil s'affiche immediatement, sans attendre le serveur mail.
  Un envoi synchrone ferait tourner le navigateur jusqu'a 20 secondes si le
  SMTP repond mal ;
- la notification n'arrive pas sur le telephone pendant que la personne finit
  de remplir le formulaire.

Un echec d'envoi n'empeche jamais la creation du compte : la personne est
devant son navigateur, et le panneau lui dit la meme chose. L'echec part dans
les logs.

**Comptes crees avant la configuration du serveur mail** : leur mail de
bienvenue a ete ecrit dans les logs au lieu d'etre envoye, et il ne repart pas
tout seul. Le bouton **Reglages > Me l'envoyer par mail** le renvoie a la
demande. C'est aussi la ou aller pour le relire des mois plus tard.

Dans l'ordre, sur une instance neuve : configurer le SMTP, tester l'envoi,
**puis** ouvrir les inscriptions. Sinon chaque nouveau compte devra passer par
ce bouton.

---

## Supprimer un compte

**Reglages > Supprimer mon compte.** Deux verrous : le mot de passe (une
session laissee ouverte sur un poste partage ne doit pas suffire) et le mot
`SUPPRIMER` a recopier (contre le clic reflexe).

Ce qui part : le compte, ses taches, ses categories et champs, ses activites,
ses creneaux de temps, ses etapes et ses pieces jointes -- fichiers sur le
disque compris. Les autres comptes ne sont pas touches.

**Il n'y a pas de corbeille.** La seule restauration possible passe par la
sauvegarde de la base cote serveur :

```bash
systemctl stop taskflow
cp /root/backups/taskflow-AAAA-MM-JJ.db /opt/taskflow/data/taskflow.db
rm -f /opt/taskflow/data/taskflow.db-wal /opt/taskflow/data/taskflow.db-shm
chown taskflow:taskflow /opt/taskflow/data/taskflow.db
systemctl start taskflow
```

Cette copie restaure **toute l'instance** a la date de la sauvegarde, pas le
seul compte supprime : les autres comptes perdraient ce qu'ils ont fait
depuis. A n'envisager que pour une suppression accidentelle constatee tout de
suite.

---

## Apercu quand on partage le lien

Les pages declarent des balises Open Graph : un lien colle dans une messagerie
affiche le titre, une description et l'icone. Sans elles, seul le titre
apparait -- le favicon n'est jamais utilise pour l'apercu.

L'image et l'adresse viennent de `BASE_URL`, elles doivent donc etre
absolues et joignables depuis l'exterieur. Si l'apercu reste vide, verifie
d'abord que cette adresse s'ouvre depuis un reseau mobile :

```bash
curl -sI https://TON_DOMAINE/static/icon-512.png | head -1
```

Les messageries **gardent les apercus en cache**, parfois plusieurs jours.
Un lien deja partage avant l'ajout de ces balises continuera d'apparaitre
sans image : teste avec une adresse legerement differente
(`.../login?v=2`) pour forcer une nouvelle lecture.

---

## « Formulaire expire ou invalide »

Ce refus vient du controle CSRF : le jeton du formulaire ne correspond pas a
celui de la session. Trois causes, par ordre de frequence.

**Le navigateur integre d'une application.** Ouvrir le lien depuis Instagram,
Facebook ou Messenger lance un navigateur interne qui bloque souvent les
cookies. La page d'erreur le dit et invite a rouvrir dans Safari ou Chrome.
C'est la cause la plus frequente quand seuls les nouveaux venus sont bloques.

**Une page HTML mise en cache par un intermediaire.** Si Cloudflare ou un
reverse proxy garde la page de connexion, tous les visiteurs recoivent le
jeton du premier d'entre eux, et le `Set-Cookie` disparait au passage.
L'application envoie desormais `Cache-Control: no-store` sur toutes les pages
HTML pour l'empecher. Pour verifier cote Cloudflare :

```bash
curl -sI https://TON_DOMAINE/login | grep -i "cf-cache-status\|cache-control"
```

`cf-cache-status: DYNAMIC` ou `BYPASS` est correct. Un `HIT` signale une
regle de cache a desactiver sur ce domaine.

**Une page laissee ouverte trop longtemps**, ou une session expiree apres 14
jours. Recharger suffit.

Les refus sont traces avec leur cause :

```bash
journalctl -u taskflow | grep CSRF
```

`session absente` designe un probleme de cookie, `jeton different` une page
perimee ou mise en cache.

---

## Rappels : quand partent-ils ?

Trois reglages, page **Reglages** :

| Reglage | Role |
|---|---|
| **Premier rappel (jours avant l'echeance)** | Ouvre la fenetre. `2` = les rappels commencent 2 jours avant. `0` = le jour meme. |
| **Heure d'envoi** | Heure a laquelle le rappel part chaque fois. |
| **Ensuite, relancer** | Tous les jours, un jour sur deux, tous les 3 jours, chaque semaine, ou une valeur libre. |

Exemple : echeance vendredi 18 h, premier rappel 2 jours avant, heure 07 h 30,
relance tous les 2 jours. Un mail part mercredi 07 h 30, un autre vendredi,
puis dimanche, mardi... tant que la tache n'est pas terminee.

Les relances **s'arretent 14 jours apres l'echeance** : une tache oubliee ne
produit pas un mail tous les matins jusqu'a la fin des temps. Constante
`MAX_DAYS_AFTER_DEADLINE` dans `app/scheduler.py`.

Deux details qui evitent les surprises :

- **Precision de 15 minutes.** Le planificateur passe toutes les
  `REMINDER_CHECK_MINUTES` minutes. Un rappel regle sur 07 h 30 part donc entre
  07 h 30 et 07 h 45.
- **Le comptage se fait en jours de calendrier**, pas en heures. Sinon un envoi
  a 07 h 35 lundi bloquerait celui de 07 h 30 mardi, faute de 24 h ecoulees.

Changer l'echeance d'une tache remet son compteur a zero.

### Regler une tache en particulier

Le bloc **Rappels** du formulaire permet de sortir des reglages du compte. Un
champ **laisse vide retombe sur le reglage du compte**, ce qui permet de ne
changer que l'heure, ou que la frequence.

Attention : **0 jour avant n'est pas la meme chose qu'un champ vide**. `0`
veut dire « rappel le jour meme », vide veut dire « utilise mon reglage
general ». Le code distingue les deux avec un test `is not None` plutot qu'un
test de veracite (`app/models.py`, methodes `eff_*`).

### Chaque compte, son adresse

Un rappel part **toujours** sur l'adresse de connexion du proprietaire de la
tache. C'est la seule adresse connue de l'application.

Le bouton « Lancer les rappels maintenant » des reglages **ne declenche que
tes propres rappels**, jamais ceux des autres comptes. Le job automatique,
lui, passe sur tout le monde.

---

## Journal des suppressions et restauration

Une sauvegarde restauree ramene les donnees telles qu'elles etaient a sa
date, **y compris celles d'un compte supprime depuis**. Sans trace
exterieure, la suppression serait silencieusement annulee.

Le journal enregistre chaque effacement (compte ou tache) dans un fichier
JSON, une ligne par evenement, avec le strict minimum : adresse, date, motif.
Pas le contenu -- conserver ce qu'on vient d'effacer serait absurde.

**Il doit vivre hors du volume sauvegarde.** Sur un conteneur LXC :

```bash
mkdir -p /srv/taskflow-journal
pct set <CTID> -mp0 /srv/taskflow-journal,mp=/var/lib/taskflow-journal
```

Puis dans `.env` :

```
DELETION_LOG_PATH=/var/lib/taskflow-journal/deletions.jsonl
```

Pense a exclure ce chemin de tes sauvegardes cote hote : restaure avec le
reste, il aurait oublie ce qu'il doit rejouer.

### Apres une restauration

Avant de remettre le service en ligne :

```bash
systemctl stop taskflow
cd /opt/taskflow
.venv/bin/python reapply_deletions.py            # montre ce qui serait fait
.venv/bin/python reapply_deletions.py --faire    # applique
systemctl start taskflow
```

Sans `--faire`, le script n'ecrit rien. La commande se tape souvent dans
l'urgence d'une remise en service, et une suppression lancee par megarde ne
se rattrape pas.

Un echec d'ecriture du journal n'interrompt jamais une suppression : refuser
d'effacer un compte parce qu'un disque est plein reviendrait a retenir les
donnees de quelqu'un qui a demande leur effacement. L'echec est trace dans
les logs, et il faudra rejouer cette suppression a la main.

---

## Comptes dormants

Conserver indefiniment les donnees de quelqu'un qui ne revient jamais n'a
aucune justification : elles restent exposees a une fuite pour rien.

Deux etapes, jamais une seule. Apres `INACTIVE_WARN_DAYS` sans connexion, un
mail previent et annonce la date de suppression. Apres
`INACTIVE_DELETE_DAYS`, le compte part -- **a condition** d'avoir recu son
avertissement au moins 14 jours plus tot.

Ce second garde-fou compte autant que le premier : si le mail n'est pas parti
(SMTP en panne, adresse invalide), la suppression n'a pas lieu. Effacer sans
avoir prevenu serait pire que garder trop longtemps.

Se connecter une fois remet tout a zero : `last_login_at` est mis a jour et
l'avertissement efface. Cette date est la seule trace de frequentation
conservee -- une date, ecrasee a chaque connexion, ni IP ni pages vues.

Le job tourne une fois par jour, a 4 h 20.

---

## Reglages du serveur

### Journal d'acces

L'unite systemd lance uvicorn avec `--no-access-log`. Sans cette option,
chaque URL demandee est ecrite dans le journal -- **y compris l'adresse du
flux agenda**, qui contient un jeton tenant lieu de mot de passe. Il finissait
en clair dans `journalctl` a chaque rafraichissement d'agenda, des centaines
de fois par jour. Les erreurs de l'application restent tracees.

### Retention des logs systeme

Les logs contiennent des adresses mail (envois de rappels, avertissements).
Les garder indefiniment contredit la duree de conservation annoncee :

```bash
mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/retention.conf <<'CONF'
[Journal]
MaxRetentionSec=90day
SystemMaxUse=200M
CONF
systemctl restart systemd-journald
```

`MaxRetentionSec` efface les entrees plus anciennes que 90 jours,
`SystemMaxUse` plafonne la taille totale. Verification :

```bash
journalctl --disk-usage
journalctl -u taskflow --since "90 days ago" | head -1
```

---

## Confidentialite et mentions legales

Page publique **/confidentialite**, avec un lien en pied de la page de
connexion et des reglages. Publique a dessein : quelqu'un a qui tu envoies un
lien doit pouvoir lire ce qu'il advient de ses donnees **avant** de creer un
compte.

A renseigner dans `.env` avant d'ouvrir les inscriptions :

```
LEGAL_OPERATOR=Ton nom
LEGAL_LOCATION=Ta ville
LEGAL_CONTACT=toi@exemple.com
BACKUP_RETENTION_DAYS=90
```

Par defaut la page reste **generique** : aucun lieu, aucun service devant le
site, pas d'autorite de controle nommee, pas de chiffrement des sauvegardes
annonce. Chaque mention s'ajoute seulement si tu la renseignes :

```
LEGAL_CDN=Cloudflare                       # service devant le site
LEGAL_AUTHORITY=CNIL|https://www.cnil.fr   # autorite de controle
BACKUP_ENCRYPTED=true                      # sauvegardes chiffrees
LEGAL_NONPROFIT=true                       # gratuit, a titre personnel
```

`BACKUP_RETENTION_DAYS` doit correspondre a la **retention reelle** de tes
sauvegardes. Annoncer 90 jours sur la page et en conserver 365 cote serveur
rendrait la mention fausse, ce qui est pire que de ne rien annoncer.

La page couvre les donnees collectees, qui peut y acceder, les
sous-traitants (fournisseur de mail, de sauvegarde, et service devant le site s'il y en a un), la duree de conservation, le
cookie de session, et les trois droits : recuperer, corriger, effacer.

---

## Telecharger ses donnees

**Reglages > Compte > Telecharger mes donnees** produit un ZIP contenant
`donnees.json` (taches, categories, activites, creneaux, jours off, reglages) et le
dossier `fichiers/` avec les pieces jointes sous leur nom d'origine.

Le JSON est lisible dans n'importe quel editeur : dates en clair, minutes en
entiers. Tout est assemble en memoire, sans fichier temporaire a nettoyer.

C'est le filet avant « Supprimer mon compte », qui n'a pas de corbeille.

---

## La page Reglages

Les cartes sont rangees en quatre sous-sections, dans l'esprit des parametres
Gmail :

| Onglet | Contenu |
|---|---|
| **Personnalisation** | Apparence, Categories, Rappels et capacite, Conges et jours feries |
| **Notifications et agenda** | Envoi des mails, Flux agenda (ICS) |
| **Compte** | Mot de passe, Precision de tes estimations, Telecharger mes donnees, Supprimer mon compte |
| **A propos** | Presentation de l'outil, Retours, et pour l'administrateur : mises a jour, envoi des mails, candidatures |

Toutes les cartes a la suite faisaient une page interminable ou « Supprimer mon
compte » voisinait avec le choix des couleurs. Le regroupement suit
l'intention, pas l'ordre d'ecriture.

Trois points sur l'implementation :

- **tout est rendu par le serveur**, le changement d'onglet ne fait aucun
  appel reseau. Sans JavaScript, les cartes s'affichent a la suite :
  moins joli, entierement utilisable ;
- **l'onglet courant est retenu** dans le navigateur, et repris dans
  l'adresse (`/settings#compte`). La plupart des formulaires de cette page
  rechargent `/settings` : retomber sur le premier onglet a chaque
  enregistrement serait penible ;
- **la visite guidee ouvre l'onglet** avant de pointer un element qu'il
  contient (`tfOngletOuvrir`). Un element masque mesure zero par zero, et le
  projecteur se poserait dans un coin de l'ecran.

---

## Modeles de projet

A la creation d'un projet, la liste **Categorie** propose des modeles :
**Fete** (taches et budget : tarifs, groupes de participants, paiements,
depenses) et **General** (taches seulement). Le modele decide si le projet
a la page budget, et quels exemples ses champs affichent.

Pour ajouter le tien -- voyage de groupe, mariage, demenagement -- voir
**[Creer son propre modele de projet](docs/modeles-projet.md)** : une
entree dans `app/modeles_projet.py`, ses traductions, et les tests pour
verifier.

---

## Conges et jours feries

**Reglages > Personnalisation > Conges et jours feries.** Trois sortes :

| Sorte | Exemple |
|---|---|
| **Conge** | Une semaine de vacances, un jour pose |
| **Jour ferie** | Noel, fetes nationales -- peut se repeter chaque annee |
| **Fermeture du bureau** | La fermeture de fin d'annee, d'une date a une autre |

Un jour off compte partout comme un jour non travaille : capacite nulle au
tableau de bord, au calendrier et au planning, qui ne propose jamais d'y
deplacer du travail. Rappels et recap du matin se mettent en pause ces
jours-la (au choix), et le recap annonce les jours off a venir.

Quand deux sortes se chevauchent, le ferie l'emporte sur le conge, qui
l'emporte sur la fermeture : c'est le libelle affiche ce jour-la.

---

## Apparence

**Reglages > Apparence.** Theme clair, sombre, ou « comme mon systeme » qui
bascule tout seul le soir. Sept couleurs d'accent, reprises par les boutons,
les liens actifs et les barres de charge.

Le choix vit sur le compte, pas dans le navigateur : quelqu'un qui passe du
telephone a l'ordinateur retrouve son reglage. Un reglage qu'il faut refaire
sur chaque appareil n'est pas un reglage.

Deux details qui expliquent le code :

- **la couleur est une liste fermee** (`ACCENTS` dans `app/main.py`). Un accent
  trop clair rendrait illisible le texte blanc des boutons, et personne ne
  verifie un contraste avant de choisir. Les deux valeurs sont revalidees
  cote serveur : elles finissent dans un attribut HTML et une variable CSS ;
- **le survol des boutons est calcule** (`filter: brightness`) et non code en
  dur. Une teinte figee jurerait avec six couleurs sur sept.

Le theme sombre tient en une redefinition de huit variables CSS. C'est ce que
paie la discipline d'avoir evite les couleurs en dur dans toute la feuille.

---

## Retours des utilisateurs

Un encadre en bas des reglages permet d'ecrire a la personne qui heberge le
service. Chaque retour part par mail a `ADMIN_EMAIL` **et** est enregistre en
base : un mail peut se perdre, et un retour perdu est un retour qu'on ne
saura jamais avoir recu.

```bash
cd /opt/taskflow
.venv/bin/python feedback.py              # les retours non traites
.venv/bin/python feedback.py --tous       # tout l'historique
.venv/bin/python feedback.py --traite 12  # marquer le retour 12 comme traite
```

Un retour survit a la suppression du compte qui l'a ecrit : l'adresse est
recopiee au moment de l'envoi, de sorte que le besoin exprime reste lisible.

---

## Repousser une tache

Bouton **+1 j** sur chaque ligne de liste, et sur la fiche un bloc
**Repousser** avec +1 jour, +3 jours, +1 semaine, +1 mois et un champ libre.

Deux regles a connaitre :

- **une echeance deja passee repart d'aujourd'hui**, pas de son ancienne
  date. Sinon repousser trois fois une tache en retard de dix jours la
  laisserait dans le passe, et le bouton semblerait ne rien faire ;
- **l'heure est conservee** : une tache prevue a 17 h reste a 17 h.

Le compteur de rappels repart de zero, comme pour toute modification
d'echeance.

---

## Couper les mails

Page **Reglages**, deux interrupteurs independants : **Rappels par mail** et
**Recap du matin**. Les deux etats sont ecrits en toutes lettres, la pastille
claire designe la position en cours.

Techniquement ce sont deux boutons radio et non une case a cocher : une case
decochee n'envoie rien au serveur, ce qui rend le « non » indiscernable d'un
champ absent. Ici une valeur part toujours.

Couper les rappels n'empeche ni le recap ni le mail de test ; couper les deux
suffit a ne plus rien recevoir, sans supprimer le compte.

---

## Recap du matin

Un seul mail par jour, a l'heure choisie dans les reglages (9 h par defaut).
Il contient ce qui est en retard, ce qui tombe aujourd'hui, les activites du
jour, et la charge comparee a la capacite disponible.

Distinct des rappels par tache : le rappel dit « cette echeance approche », le
recap dit « voila ta journee ». Son suivi vit sur le compte
(`digest_sent_at`), pas sur les taches -- sinon l'envoi de 9 h remettrait le
compteur des rappels a zero et bloquerait celui de 7 h 30 du lendemain.

**Rien a signaler = pas de mail.** Un recap vide recu tous les matins devient
un mail qu'on n'ouvre plus. La date d'envoi est quand meme enregistree, sinon
le passage suivant a 9 h 15 verrait une tache creee entre-temps et enverrait
un « recap du matin » a midi.

Il se coupe d'une case a decocher, sans toucher aux rappels.

---

## Comment fonctionne l'estimation apprise

1. Tu crees une tache avec une categorie, un type, une quantite et une duree.
2. Quand tu la termines, tu saisis le **temps reellement passe**.
3. A la creation suivante, le champ duree se remplit tout seul avec une
   **moyenne ponderee des 12 dernieres taches comparables** -- les recentes
   pesent plus lourd (`app/estimator.py`, constante `DECAY`).
4. Les durees sont ramenees **a l'unite** avant d'etre moyennees, puis
   remultipliees par la quantite demandee.
5. Les valeurs aberrantes (au-dela de 3x la mediane) sont ecartees.

### Les trois niveaux de precision

L'application cherche du plus fin au plus grossier, et s'arrete au premier
niveau ou elle a au moins 2 taches terminees :

| Niveau | Base de calcul | Message affiche |
|---|---|---|
| 1 | Meme categorie **et** meme type | « 3 tache(s) du meme type » |
| 2 | Meme categorie, tous types confondus | « 5 tache(s) de cette categorie » |
| 3 | Toutes categories | « 8 dernieres taches, toutes categories » |

Sans rien de termine, aucune suggestion : a toi d'estimer.

### Saisir une duree

Des pastilles en un clic (30 min, 1 h, 2 h, 4 h, 8 h) couvrent la plupart des
cas, et la case au bout de la rangee accepte n'importe quelle valeur : `45`,
`1h30`, `2h15`, `90min`. Les pastilles gardent les durees comparables entre
elles, ce qui rend l'apprentissage nettement plus stable qu'avec des valeurs
du genre 37 ou 52 minutes. Liste modifiable dans `app/utils.py`, constante
`DURATION_CHOICES`.

Le tableau de bord affiche en plus ton **biais** : sous-estimes-tu ou
sur-estimes-tu systematiquement ? C'est souvent l'information la plus utile.

---

## Categories et champs

Page **Reglages** : renommer, changer la couleur, ajouter, supprimer.

Renommer ne casse rien : les taches sont liees par identifiant, pas par nom.
Supprimer une categorie **ne supprime aucune tache** : les taches concernees
repassent « sans categorie ».

Chaque categorie peut demander des informations supplementaires au moment de
creer une tache. Trois roles possibles :

| Role | Effet sur l'estimation |
|---|---|
| **Type** | Point de reference principal. L'application apprend separement le temps de chaque type. Un seul par categorie. |
| **Quantite** | Multiplie l'estimation. Les durees sont apprises **par unite**, donc une tache de 10 unites n'ecrase pas la moyenne. Un seul par categorie. |
| **Information seule** | Stockee et rappelee dans le mail, sans effet sur le calcul. |

Si une valeur n'est pas dans la liste, choisir **Autre...** ouvre un champ
libre, et la valeur saisie est ajoutee aux options pour la fois suivante.

---

## Activites : ce qui occupe sans etre du travail

Sport, rendez-vous, cours. Une activite **retire du temps disponible** au lieu
d'ajouter de la charge. C'est la distinction importante : 1 h 30 de sport sur
une journee de 6 h laisse 4 h 30 de travail possible, et c'est ce chiffre-la
que le tableau de bord, le calendrier et le planning utilisent.

Ajouter le sport a la charge afficherait « journee saturee » alors que la
saturation ne vient pas du travail.

Une activite n'a ni duree reelle, ni chronometre, ni etapes, et **n'entre
jamais dans l'apprentissage des estimations** : un volley hebdomadaire melange
aux taches ferait croire a l'estimateur qu'on sait faire quelque chose en
1 h 30 tous les mardis.

Le **type** (Sport, Rendez-vous, Perso, Famille, Administratif) sert au
classement et a la couleur au calendrier. La liste n'est pas fermee :
choisir **Autre...** ouvre un champ libre, et la valeur saisie est reproposee
les fois suivantes -- « Kine », « Cours de guitare », « Benevolat ». Ces types
appartiennent au compte : ils n'apparaissent pas chez les autres.

Quatre rythmes : une fois, quotidien, hebdomadaire, mensuel, avec un
intervalle configurable (tous les N jours / semaines / mois). Les occurrences
ne sont pas stockees : elles sont calculees a l'affichage a partir de la
regle. Une seance annulee se « saute » sans casser la serie.

---

## Planning : replanification assistee

Deux questions, un seul calcul de fond -- la capacite libre jour par jour.

**« Ma semaine tient-elle debout ? »** Les journees au-dessus de la capacite
sont reperees, et pour chacune l'application propose des decalages concrets.

**« Pour quand puis-je m'engager ? »** On additionne la capacite libre jour
apres jour jusqu'a absorber le travail demande.

Trois principes :

- **Rien ne bouge tout seul.** L'application propose, tu valides.
- **On decale vers l'avant en priorite** : avancer une tache tient la promesse
  faite, la repousser la met en danger.
- **Les jours de repos comptent pour zero.** Ils viennent de tes reglages,
  conges et jours feries compris.

Tout ce qui est en retard est empile sur aujourd'hui : c'est du travail a
faire maintenant, pas a la date ou il aurait du etre fini.

---

## Suivi du temps

Tout l'apprentissage repose sur la duree reellement passee. Saisie de memoire
en fin de semaine, elle est approximative, et l'estimation qui en decoule
l'est autant.

**Le chronometre.** Bouton *Demarrer le chronometre* sur la fiche de tache. Le
decompte apparait dans la barre du haut et **suit d'une page a l'autre** : il
vit en dehors de la zone rafraichie automatiquement, et l'etat est reverifie
toutes les 30 secondes. Un chronometre lance depuis le telephone apparait donc
sur l'ordinateur sans recharger.

**Un seul chronometre a la fois.** En demarrer un ailleurs arrete
automatiquement le precedent et l'annonce. Deux creneaux en parallele
produiraient un temps cumule superieur au temps reellement passe.

**La saisie manuelle**, pour les fois ou l'application n'etait pas sous la
main : date, heure de debut, heure de fin, note. Un creneau qui finit avant
son heure de debut est compris comme passant minuit -- de 22 h a 1 h fait
trois heures. Au-dela de 16 h d'affilee, la saisie est refusee : c'est presque
toujours une faute de frappe.

**Ce qui fait autorite** : des qu'il existe au moins un creneau, la duree
reelle est leur somme, et le champ « Duree reelle » est ignore. Une seule
source de verite a la fois.

---

## Taches recurrentes

Au moment ou tu termines une tache recurrente, la suivante est creee
automatiquement : memes categorie, type, quantite, duree estimee, reglages de
rappel et etapes (decochees). La duree reelle n'est pas recopiee.

Le point de depart du calcul est le choix important :

| Reglage | Effet | Pour quoi |
|---|---|---|
| **Depuis l'echeance prevue** | Le rythme reste regulier meme si tu prends du retard | Loyer, sauvegarde du 1er du mois, declarations |
| **Depuis la date de realisation** | L'intervalle est toujours respecte | Vidange tous les 6 mois, entretien |

Si une occurrence est terminee tres en retard, le code avance d'un cycle a la
fois jusqu'a retomber dans le futur, plutot que de creer une tache nee en
retard.

---

## Etapes, pieces jointes, recherche

**Etapes** : colle plusieurs lignes d'un coup, une etape est creee par ligne.
Les fleches montent et descendent une etape d'un cran. Cocher une case
n'oblige pas a enregistrer toute la tache.

**Pieces jointes** : JPG, PNG, WEBP, GIF, HEIC, PDF, 10 Mo maximum
(`MAX_UPLOAD_MB`). Les fichiers sont stockes **sur le disque**, dans
`/opt/taskflow/data/uploads`, pas en base. Deux precautions dans le code : le nom
d'origine n'est jamais utilise sur le disque (un fichier appele
`../../quelquechose` ne peut donc pas faire ecrire ailleurs), et la liste des
types acceptes est fermee.

**Recherche** : champ dans la barre du haut, deux caracteres minimum. Elle
porte sur les intitules, les notes et les types, taches terminees incluses --
retrouver ce qu'on a fait l'an dernier est le cas d'usage principal. Elle ne
sort jamais du compte.

---

## Flux agenda (ICS)

Reglages -> **Flux agenda** -> **Activer le flux**. L'adresse obtenue s'ajoute
a Google Agenda, Apple Calendrier, Thunderbird ou au calendrier du telephone.
Elle ressemble a :

```
https://taskflow.mondomaine.tld/feed/<jeton>.ics
```

La partie avant `/feed/` vient de `BASE_URL` dans `.env`. Si elle affiche une
IP privee du genre `http://192.168.1.50:8000`, l'adresse fonctionnera chez toi
mais pas depuis un telephone en 4G : corrige `BASE_URL` puis relance le
service.

Chaque tache devient un creneau : il **commence a l'echeance moins la duree
estimee** et finit a l'echeance. Une tache de 3 h prevue pour 17 h occupe donc
14 h - 17 h, ce qui donne une lecture realiste de la journee plutot qu'un
point a 17 h. Les activites partent avec leur regle de repetition (RRULE).

**L'adresse tient lieu de mot de passe.** Un agenda ne sait pas
s'authentifier, le secret est donc dans l'URL. Le flux est en lecture seule.
Ne la publie pas ; en cas de doute, **Regenerer l'adresse** invalide
immediatement l'ancienne.

Le rafraichissement cote Google prend souvent plusieurs heures, c'est une
limite de leur cote. Thunderbird et Apple Calendrier respectent l'intervalle
d'une heure annonce par le flux.

---

## Securite

| Dispositif | Ce qu'il protege |
|---|---|
| Mots de passe **bcrypt** | Une base volee ne livre pas les mots de passe |
| Cookie de session signe, `HttpOnly`, `SameSite=Lax` | Un script tiers ne peut pas lire la session |
| **Jetons CSRF** sur tous les formulaires | Un site malveillant ne peut pas agir en ton nom |
| **Rotation du jeton a la connexion** | Une session preparee d'avance devient invalide |
| Cloisonnement par compte | Chaque requete filtre sur `user_id` |
| `SECURE_COOKIES` | Cookie reserve au HTTPS (a activer une fois le certificat en place) |

Le service tourne sous un compte systeme sans shell, avec `ProtectSystem`,
`PrivateTmp` et `NoNewPrivileges` actives dans l'unite systemd.

---

## Rafraichissement automatique

Le tableau de bord, la liste des taches et le calendrier se remettent a jour
seuls toutes les 60 secondes, sans recharger la page : le scroll et le focus
sont conserves. Le rafraichissement se suspend quand l'onglet passe en
arriere-plan, quand un champ a le focus, et quand la session a expire.

Les formulaires en sont volontairement exclus : remplacer leur contenu
effacerait la saisie en cours.

```
LIVE_REFRESH_SECONDS=60   # 0 pour desactiver
```

---

## Structure du code

```
install.sh       installation automatique
taskflow.service unite systemd
.env.example     modele de configuration
app/
  main.py        routes web
  welcome.py     presentation d'accueil (panneau + mail de bienvenue)
  models.py      tables : users, categories, category_fields, tasks,
                 task_attributes, subtasks, attachments, time_entries,
                 activities, activity_skips
  db.py          connexion SQLAlchemy, reglages SQLite, micro-migrations
  auth.py        hachage bcrypt, session, protection des pages
  csrf.py        middleware ASGI, jetons de formulaire
  estimator.py   moyenne ponderee par type/categorie, biais, fiabilite
  planner.py     capacite jour par jour, propositions de decalage
  activities.py  depliage des occurrences a partir des regles
  scheduler.py   job de rappel, avec relances
  digest.py      recap du matin
  mailer.py      envoi SMTP avec repli console
  icsfeed.py     generation du flux ICS (RFC 5545)
  phrases.py     phrases de pied de mail selon le ton choisi
  utils.py       formatage (1h30, dates en francais)
  templates/     pages Jinja2
  static/        feuille de style, rafraichissement, icones
test_correctifs.py  suite de tests (base jetable, ne touche pas la prod)
reset_password.py   reinitialisation d'un mot de passe depuis le serveur
delete_account.py   liste et suppression des comptes depuis le serveur
feedback.py         lecture des retours laisses par les utilisateurs
reapply_deletions.py  rejoue les suppressions apres une restauration
app/deletions.py    journal des suppressions, hors base
app/inactivity.py   avertissement et purge des comptes dormants
```

Lancer les tests apres un deploiement :

```bash
cd /opt/taskflow
.venv/bin/pip install httpx2 openpyxl     # une fois : outils servant aux tests seulement
.venv/bin/python test_correctifs.py
```

---

## Phase 2 : Google Agenda

La colonne `google_event_id` existe deja dans la table `tasks`, donc aucune
migration ne sera necessaire. Le travail restant : projet Google Cloud, API
Calendar, identifiant OAuth 2.0, table `google_credentials` pour stocker le
refresh token par compte, puis creation/mise a jour de l'evenement a chaque
enregistrement de tache. Google exige HTTPS pour les URI de redirection.

---

## Licence

MIT -- voir [LICENSE](LICENSE).
