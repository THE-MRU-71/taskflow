# Guides video des modeles de projet

Outils de fabrication, pas utilises par l'application. Ils filment la vraie
interface avec Playwright, puis assemblent la video avec ffmpeg.

Sur un poste de developpement (pas sur le serveur) :

    pip install playwright && playwright install chromium
    export DATABASE_URL=sqlite:////tmp/demo.db SECRET_KEY=x SMTP_HOST= \
           REQUIRE_EMAIL_VERIFICATION=false RATE_LIMIT_ENABLED=false
    python3 outils/guides/base_demo.py .          # 2 comptes de demonstration
    python3 -m uvicorn app.main:app --port 8766 & # l'app sur cette base
    # Francais
    python3 outils/guides/tournage_fete.py /tmp/images fr
    python3 outils/guides/montage.py /tmp/images app/static/guides/fete.mp4
    cp /tmp/images/00.jpg app/static/guides/fete.jpg   # image d'attente
    # Anglais : repartir d'une base neuve (base_demo.py + relancer l'app)
    python3 outils/guides/tournage_fete.py /tmp/images-en en
    python3 outils/guides/montage.py /tmp/images-en app/static/guides/fete-en.mp4
    cp /tmp/images-en/00.jpg app/static/guides/fete-en.jpg

Les legendes et les donnees de demonstration de chaque langue sont dans le
dictionnaire TEXTES en haut de tournage_fete.py.

Nouveau modele : copier tournage_fete.py, changer les etapes et legendes,
puis declarer "guide", "guide_langues" et "etapes" dans app/modeles_projet.py.
