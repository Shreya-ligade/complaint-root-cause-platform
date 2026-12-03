import random
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from .models import Complaint, User
from . import config, nlp
from .security import hash_pw

TEMPLATES = {
 "pack": ["parcel arrived crushed and the box was torn", "box badly damaged, product broken inside", "packaging leaked and item arrived dented"],
 "app": ["app crash on login after the update", "mobile app freeze and error when I sign in", "login bug since the new release, app keeps crashing"],
 "deliv": ["delivery delayed by a week, courier never updated tracking", "shipment arrived very late", "late delivery and no tracking info"],
 "bill": ["I was overcharged on my invoice and need a refund", "billing error, charged twice for payment", "refund still not received for the wrong charge"],
 "svc": ["support agent was rude and unhelpful", "waiting too long for service staff", "customer service rude, no resolution"],
}
def ensure_admin(db: Session):
    if not db.query(User).filter_by(email=config.ADMIN_EMAIL).first():
        db.add(User(email=config.ADMIN_EMAIL, password_hash=hash_pw(config.ADMIN_PASSWORD), role="admin")); db.commit()

def seed_demo(db: Session, n: int = 300) -> int:
    """Idempotent: does nothing if any complaints exist. All rows flagged is_synthetic."""
    if db.query(Complaint).count(): return 0
    rnd = random.Random(7); base = datetime.utcnow() - timedelta(days=60)
    vendors = ["AcmePack", "BoxCo", "SafeShip"]; regions = ["North", "South", "East", "West"]
    for i in range(n):
        k = rnd.choices(list(TEMPLATES), weights=[3, 3, 3, 2, 2])[0]
        v, r = rnd.choice(vendors), rnd.choice(regions); batch = f"B-{rnd.randint(10, 20)}"; rel = rnd.choice(["v2.1", "v2.2", "v2.3"])
        # injected ground-truth causes
        if k == "pack" and rnd.random() < 0.8: v, batch = "AcmePack", "B-17"
        if k == "app" and rnd.random() < 0.85: rel = "v2.3"
        if k == "deliv" and rnd.random() < 0.7: r = "South"
        txt = rnd.choice(TEMPLATES[k]) + rnd.choice(["", " please help", " very disappointing", ""])
        db.add(Complaint(external_id=f"SYN-{i:04d}", description=txt, source=rnd.choice(["web", "email", "app"]), region=r, vendor=v,
            product_batch=batch, software_release=rel, status=rnd.choice(["open", "open", "resolved"]),
            created_at=base + timedelta(days=rnd.random() * 60), is_synthetic=True, **nlp.analyse(txt)))
    db.commit(); return n
