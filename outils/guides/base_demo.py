"""Base de demonstration pour le tournage : deux comptes, User ID fixes."""
import sys
from datetime import datetime

sys.path.insert(0, sys.argv[1])
from app.db import init_db, SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.auth import hash_password  # noqa: E402

init_db()
with SessionLocal() as db:
    for email, code in (("thomas@exemple.com", "Thomas0326"), ("sarah@exemple.com", "Sarah4821")):
        db.add(User(email=email, password_hash=hash_password("motdepasse1"), user_code=code,
                    email_verified_at=datetime.now(), onboarded_at=datetime.now(),
                    capacity_set_at=datetime.now(), last_seen_announcement_id=10**6))
    db.commit()
