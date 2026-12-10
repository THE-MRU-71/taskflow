import logging
import smtplib
import socket
import ssl

from email.message import EmailMessage

from .config import settings

log = logging.getLogger("taskflow.mail")


def smtp_mode() -> str:
    """console = pas de serveur configure, smtp = envoi reel."""
    return "smtp" if settings.smtp_host else "console"


def send_email(to: str, subject: str, body: str, cfg=None) -> tuple[bool, str]:
    """Envoie un mail texte.

    Renvoie (succes, detail). `detail` contient la cause exacte en cas
    d'echec, pour l'afficher dans l'interface au lieu de la laisser mourir
    dans les logs.

    `cfg` : reglages a utiliser a la place de `settings` (test d'une
    configuration avant de l'enregistrer, page /configuration/mails).
    """
    c = cfg or settings
    if not c.smtp_host:
        log.info("[MAIL CONSOLE] a=%s | sujet=%s\n%s", to, subject, body)
        return False, (
            "Aucun serveur SMTP configuré : le message a été écrit dans les logs "
            "(journalctl -u taskflow) au lieu d’être envoyé. Configure les mails "
            "dans Réglages > À propos (compte administrateur) ou SMTP_HOST dans .env."
        )

    # Un en-tete ne peut pas contenir de saut de ligne : le sujet est remis
    # sur une ligne, et une adresse invalide donne un echec propre (False)
    # au lieu d'une exception qui interromprait toute une boucle d'envois.
    try:
        message = EmailMessage()
        message["From"] = c.smtp_from or c.smtp_user
        message["To"] = to
        message["Subject"] = " ".join(str(subject).split())
        message.set_content(body)
    except (ValueError, TypeError) as e:
        log.warning("Mail non construit (en-tete invalide) : %s", e)
        return False, f"En-tête de mail invalide : {e}"

    try:
        if getattr(c, "smtp_ssl", False) or c.smtp_port == 465:
            server = smtplib.SMTP_SSL(
                c.smtp_host, c.smtp_port, timeout=20,
                context=ssl.create_default_context(),
            )
        else:
            server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=20)

        with server:
            if not (getattr(c, "smtp_ssl", False) or c.smtp_port == 465) and c.smtp_starttls:
                server.starttls(context=ssl.create_default_context())
            if c.smtp_user:
                server.login(c.smtp_user, c.smtp_password)
            server.send_message(message)

        log.info("Mail envoye a %s (%s)", to, subject)
        return True, f"Message remis à {c.smtp_host} pour {to}."

    except smtplib.SMTPAuthenticationError as e:
        log.warning("Authentification SMTP refusee : %s", e)
        return False, (
            "Authentification refusée. Vérifie SMTP_USER et SMTP_PASSWORD. "
            "Avec Gmail il faut un mot de passe d’application de 16 caractères, "
            f"pas ton mot de passe habituel. Code serveur : {e.smtp_code}"
        )
    except smtplib.SMTPRecipientsRefused:
        return False, f"Le serveur a refusé le destinataire {to}."
    except smtplib.SMTPSenderRefused as e:
        return False, (
            f"Expéditeur refusé ({message['From']}). La plupart des fournisseurs "
            "exigent que SMTP_FROM soit identique à SMTP_USER. "
            f"Code serveur : {e.smtp_code}"
        )
    except smtplib.SMTPNotSupportedError as e:
        return False, (
            f"Opération non prise en charge par le serveur ({e}). Essaie "
            "SMTP_STARTTLS=false, ou le port 465 qui fait du SSL direct."
        )
    except (socket.timeout, TimeoutError):
        return False, (
            f"Délai dépassé vers {c.smtp_host}:{c.smtp_port}. Le port "
            "est probablement filtré. Teste depuis le conteneur : "
            f"nc -vz {c.smtp_host} {c.smtp_port}"
        )
    except socket.gaierror:
        return False, (
            f"Nom introuvable : {c.smtp_host}. Vérifie l’orthographe et la "
            "résolution DNS du conteneur (cat /etc/resolv.conf)."
        )
    except ConnectionRefusedError:
        return False, (
            f"Connexion refusée sur {c.smtp_host}:{c.smtp_port}. "
            "Le port est fermé ou le serveur écoute ailleurs."
        )
    except ssl.SSLError as e:
        return False, (
            f"Erreur TLS : {e}. Le port 587 attend STARTTLS (SMTP_STARTTLS=true), "
            "le port 465 attend du SSL direct."
        )
    except Exception as e:
        log.exception("Echec de l'envoi du mail a %s", to)
        return False, f"{type(e).__name__} : {e}"
