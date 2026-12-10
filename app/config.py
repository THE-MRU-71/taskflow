from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Toutes ces valeurs se surchargent depuis le fichier .env."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Securite ---
    secret_key: str = "change-moi-absolument"
    # Ancien interrupteur, garde pour les .env existants : false ferme les
    # inscriptions quel que soit REGISTRATION_MODE.
    allow_registration: bool = True
    # Facon d'entrer sur l'instance :
    #   candidature : la personne remplit une demande, l'administrateur
    #                 (ADMIN_EMAIL) l'accepte ou la refuse, une invitation
    #                 part par mail ; l'administrateur peut aussi inviter
    #                 directement une adresse ;
    #   open        : n'importe qui cree son compte (ancien comportement) ;
    #   closed      : plus aucune entree, ni demande ni inscription.
    # Sans ADMIN_EMAIL, personne ne peut traiter les demandes : candidature
    # se comporte alors comme closed.
    registration_mode: str = "candidature"
    # Validite du lien de confirmation d'une demande, et de l'invitation.
    candidature_confirm_hours: int = 48
    invitation_days: int = 7
    # Une demande refusee (ou une invitation jamais utilisee) est effacee
    # au bout de ce delai.
    candidature_keep_days: int = 30
    # Au-dela, les nouvelles demandes sont refusees poliment : evite qu'un
    # robot remplisse la base de demandes en attente.
    candidature_max_pending: int = 200
    # Rappel a l'administrateur quand une demande confirmee attend depuis
    # plus de N jours (puis tous les N jours tant qu'elle attend). 0 = jamais.
    candidature_remind_days: int = 3
    # Mail de retour d'experience envoye N jours apres la creation du compte,
    # une seule fois, aux personnes qui l'ont accepte dans leur demande.
    # 0 = jamais.
    feedback_after_days: int = 21
    # « Message a tous » par mail : au plus un tous les N jours (le bandeau
    # dans l'application n'est pas limite). 0 = pas de limite.
    broadcast_mail_min_days: int = 30
    # Bilan du mois par mail a l'administrateur, le 1er de chaque mois :
    # des totaux (comptes actifs, nouveaux...), jamais de nom.
    monthly_report: bool = True

    # --- Base de donnees ---
    # Pour passer a PostgreSQL plus tard :
    # postgresql+psycopg://user:pass@localhost/taskflow
    database_url: str = "sqlite:///./taskflow.db"

    # --- Envoi des rappels ---
    smtp_host: str = ""            # vide = mode console (les mails s'affichent dans les logs)
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "taskflow@localhost"
    smtp_starttls: bool = True
    # SSL des la connexion (port 465 en general). Le port 465 l'active de
    # toute facon ; ce reglage sert aux serveurs SSL sur un autre port.
    smtp_ssl: bool = False
    # Page de configuration des mails au premier lancement (3.9.0). false =
    # jamais proposee (les tests, ou une config 100 % .env).
    mail_setup_page: bool = True
    base_url: str = "http://localhost:8000"   # utilise pour les liens dans les mails
    # Frequence de passage du planificateur. C'est aussi la precision de
    # l'heure d'envoi : a 15, un rappel regle sur 08h00 part entre 08h00 et 08h15.
    reminder_check_minutes: int = 15
    # Ton des phrases ajoutees en pied des mails de rappel (app/phrases.py) :
    # neutre (aucune phrase), motivant, ou drole. Une valeur inconnue retombe
    # sur neutre sans erreur.
    reminder_tone: str = "neutre"

    # Delai avant l'envoi du mail de bienvenue, en secondes. L'envoi se fait
    # en tache de fond : ce delai ne retarde jamais l'affichage de la page
    # d'inscription. 0 pour partir immediatement.
    welcome_delay_seconds: int = 10

    # --- Mentions legales / confidentialite -------------------------------
    # Qui exploite le service, et ou. Ces valeurs s'affichent sur la page
    # publique /confidentialite. Laissees vides, la page reste accessible
    # mais sans identite : a remplir avant d'ouvrir le service a d'autres.
    legal_operator: str = ""
    legal_location: str = ""
    # Page /confidentialite (3.9.0) : chaque mention ci-dessous n'apparait
    # que si elle est renseignee ou activee. Par defaut la page reste
    # generique et n'affirme rien qui ne soit vrai partout.
    #   LEGAL_CDN        service devant le site (ex. Cloudflare), vide = aucun
    #   LEGAL_AUTHORITY  autorite de controle, « Nom|https://site », vide =
    #                    phrase generique sans adresse
    #   BACKUP_ENCRYPTED les sauvegardes sont chiffrees avant de partir
    #   LEGAL_NONPROFIT  service gratuit, a titre personnel, sans societe
    legal_cdn: str = ""
    legal_authority: str = ""
    backup_encrypted: bool = False
    legal_nonprofit: bool = False
    legal_contact: str = ""
    # Journal des suppressions, a placer sur un point de montage de l'hote :
    # il doit survivre a la restauration d'une sauvegarde de ce conteneur,
    # sinon il disparaitrait avec elle et ne servirait a rien. Vide =
    # journal desactive (aucune reapplication possible apres restauration).
    deletion_log_path: str = "/var/lib/taskflow-journal/deletions.jsonl"

    # Comptes dormants. Le premier delai declenche un avertissement par mail,
    # le second la suppression. 0 pour l'un ou l'autre desactive la purge.
    inactive_warn_days: int = 335
    inactive_delete_days: int = 365

    # Sous-traitants nommes sur la page /confidentialite. La loi demande de
    # les identifier : « un prestataire » ne renseigne personne.
    smtp_provider: str = ""
    backup_provider: str = ""

    # Duree maximale de conservation dans les sauvegardes, en jours.
    backup_retention_days: int = 90

    # Adresse prevenue a chaque creation de compte. Vide = aucun avis.
    # Sur une instance ouverte a d'autres, c'est le seul moyen de savoir qui
    # s'inscrit : il n'y a pas de compte administrateur dans l'interface, et
    # personne ne peut voir la liste des comptes depuis le navigateur.
    admin_email: str = ""

    # Cookie de session reserve aux connexions HTTPS. A passer a true des que
    # le service est expose derriere Cloudflare Tunnel ou un reverse proxy
    # avec certificat. En HTTP sur le reseau local, laisser false : sinon le
    # navigateur refuse de poser le cookie et la connexion devient impossible.
    secure_cookies: bool = False

    # --- Affichage ---
    # Rafraichissement automatique du tableau de bord et du calendrier,
    # en secondes. Mettre 0 pour desactiver completement.
    live_refresh_seconds: int = 60

    daily_capacity_minutes: int = 360         # 6 h de travail "reel" par jour par defaut

    # --- Pieces jointes ---
    # Les fichiers sont stockes sur le disque, pas en base : une base SQLite
    # qui contient des photos devient vite illisible et impossible a sauvegarder
    # rapidement. Seuls les metadonnees vont en base.
    upload_dir: str = "./uploads"
    max_upload_mb: int = 10
    # Espace total par compte, toutes pieces jointes confondues. Sans plafond,
    # un seul compte peut remplir le disque du conteneur et faire tomber le
    # service pour tout le monde. 0 = pas de plafond.
    user_quota_mb: int = 200
    # Deux garde-fous pour l'instance entiere, quel que soit le nombre de
    # comptes : espace total des pieces jointes (0 = pas de plafond), et
    # espace libre minimal a laisser sur le disque. Au-dela, les envois sont
    # refuses ; la base, elle, peut toujours grandir.
    storage_total_mb: int = 0
    min_free_disk_mb: int = 1024
    # Alerte par mail a l'administrateur (une fois par jour au plus) quand
    # l'espace libre passe sous ce seuil, avant que les envois ne soient
    # bloques. 0 = pas d'alerte.
    disk_alert_mb: int = 2048

    # --- Protection des comptes ---------------------------------------------
    # Verification de l'adresse a l'inscription. Sans elle, n'importe qui
    # peut s'inscrire avec l'adresse d'un autre, qui recevra alors des mails
    # qu'il n'a jamais demandes -- et ne pourra plus creer son propre compte.
    require_email_verification: bool = True
    # Duree de validite du lien de confirmation, en heures.
    verify_link_hours: int = 48
    # Un compte jamais confirme est supprime au bout de ce delai. Il libere
    # l'adresse pour son vrai proprietaire. 0 = jamais.
    unverified_delete_days: int = 7

    # Limitation du nombre de tentatives (connexion, inscription, envois de
    # mail). Les compteurs vivent uniquement en memoire : aucune adresse IP
    # n'est ecrite sur le disque, et un redemarrage les remet a zero.
    rate_limit_enabled: bool = True
    # En-tete qui porte la vraie adresse du visiteur, pose par Cloudflare.
    # Il n'est cru que si la connexion vient d'une adresse interne (le
    # tunnel) : voir ratelimit.resolve_ip. Si l'adresse reelle reste
    # introuvable, les limites par IP se coupent d'elles-memes et seules les
    # limites par compte s'appliquent. Diagnostic : Reglages > A propos,
    # visible uniquement du compte ADMIN_EMAIL.
    client_ip_header: str = "CF-Connecting-IP"
    # Adresses (ou reseaux, separes par des virgules) des intermediaires
    # autorises a transmettre l'adresse du visiteur dans l'en-tete ci-dessus,
    # par exemple « 192.168.1.5 » pour la machine qui fait tourner
    # cloudflared. Vide = comportement historique : toute adresse privee est
    # crue. Le renseigner empeche une autre machine du reseau local de choisir
    # l'adresse qu'elle presente.
    trusted_proxies: str = ""

    # Destinataire du journal des modifications envoye a chaque installation
    # (send_changelog.py). Vide = pas d'envoi.
    changelog_email: str = ""

    # Mise a jour depuis l'interface (Reglages > A propos, compte ADMIN_EMAIL).
    # Archives deposees par root, relatif au dossier du service ; statut et
    # demandes echanges avec le service root taskflow-update. A ne changer
    # que si install.sh a ete adapte en consequence.
    updates_dir: str = "updates"
    update_base: str = "/var/lib/taskflow-update"
    # 3.9.0 : mises a jour depuis les releases GitHub. Depot « proprietaire/
    # nom » ; jeton facultatif (lecture seule) pour un depot prive, utile pour
    # tester une release avant de la rendre publique. Verification de la
    # derniere release toutes les N heures (0 = jamais, bouton seulement).
    update_repo: str = "THE-MRU-71/taskflow"
    update_github_token: str = ""
    update_check_hours: int = 6
    update_github_api: str = "https://api.github.com"

    # En-tete Content-Security-Policy : "enforce" bloque ce qui n'est pas
    # autorise, "report" se contente de signaler dans la console du
    # navigateur (utile pour diagnostiquer), "off" le retire.
    csp_mode: str = "enforce"

    # --- Assistant IA (3.4, essai : compte administrateur seulement) ------
    # Un modele local servi par Ollama repond aux questions d'utilisation, a
    # partir du guide app/assistant_guide.md. Il ne lit aucune tache et
    # n'ecrit rien en base. Les questions ne sont jamais enregistrees.
    assistant_enabled: bool = False
    # Adresse du serveur Ollama, sans barre oblique finale. Ollama n'a pas
    # d'authentification : seule cette LXC doit pouvoir joindre le port 11434.
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    # Delai maximal d'une reponse, en secondes (un modele sur CPU est lent).
    assistant_timeout: int = 120
    # Taille du contexte donnee au modele, en tokens. Le guide en occupe
    # environ 4 000 : en dessous de 8192, le modele en oublierait une partie.
    assistant_num_ctx: int = 8192

    # --- Connexion avec Google (3.6) ---------------------------------------
    # Identifiants d'un client OAuth « Application Web » cree dans la Google
    # Cloud Console. Vides = pas de bouton Google, rien ne change. L'adresse
    # de retour a declarer chez Google : BASE_URL + /auth/google/retour.
    google_client_id: str = ""
    google_client_secret: str = ""

    @property
    def google_actif(self) -> bool:
        return bool(self.google_client_id.strip() and self.google_client_secret.strip())


settings = Settings()
