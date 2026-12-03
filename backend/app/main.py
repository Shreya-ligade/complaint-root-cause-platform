
import io
import logging
from datetime import datetime
from typing import Optional

import pandas as pd
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config, nlp, rootcause
from .db import Base, engine, get_db, SessionLocal
from .models import *
from .security import hash_pw, verify_pw, make_token, current_user, require
from .seed import ensure_admin, seed_demo
import os
import smtplib
import ssl
from email.message import EmailMessage
from dotenv import load_dotenv

from pathlib import Path

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SMTP_EMAIL = os.getenv("SMTP_EMAIL")
SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD")


def send_registration_email(to_email, user_name):
    if not SMTP_EMAIL or not SMTP_APP_PASSWORD:
        logging.warning("Email configuration missing; welcome email not sent.")
        return

    msg = EmailMessage()
    msg["Subject"] = "Registration Successful - Complaint Root Cause Platform"
    msg["From"] = SMTP_EMAIL
    msg["To"] = to_email

    msg.set_content(f"""
Hello {user_name},

Your account has been successfully registered on the Complaint Root Cause Analysis Platform.

You can now log in to submit complaints, view complaint history and explore complaint analysis.

Thank you for joining us!

Complaint Root Cause Analysis Platform
""")
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
            server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
            server.send_message(msg)

        logging.info("Registration email sent successfully.")

    except Exception:
        logging.exception("Failed to send registration email.")

log = logging.getLogger("app")

app = FastAPI(title="Complaint → Root Cause Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"]
)

ROLES = {"admin", "analyst", "manager", "agent"}


# ---------------- STARTUP ----------------

@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)

    with SessionLocal() as db:
        ensure_admin(db)
        seed_demo(db)


@app.exception_handler(Exception)
async def unhandled(request, exc):
    log.exception("Unhandled error")
    return JSONResponse(
        {"detail": "Internal server error"},
        status_code=500
    )


# ---------------- AUDIT ----------------

def audit(db, user, action, detail=""):
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            detail=detail
        )
    )


# ---------------- AUTHENTICATION ----------------

class Login(BaseModel):
    email: str
    password: str


class Register(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: str
    password: str = Field(..., min_length=8)


# ---------------- REGISTRATION ----------------

@app.post("/auth/register", status_code=201)
def register(b: Register, db: Session = Depends(get_db)):

    email = b.email.strip().lower()
    name = b.name.strip()

    existing_user = db.query(User).filter(
        func.lower(User.email) == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email already registered. Please login or use another email."
        )

    new_user = User(
        name=name,
        email=email,
        password_hash=hash_pw(b.password),
        role="agent"
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Registration failed. Please try again."
        )

        send_registration_email(new_user.email, new_user.name)

    return {
        "message": "Registration successful",
        "name": new_user.name,
        "email": new_user.email
    }


# ---------------- LOGIN ----------------

@app.post("/auth/login")
def login(b: Login, db: Session = Depends(get_db)):

    email = b.email.strip().lower()

    user = db.query(User).filter(
        func.lower(User.email) == email
    ).first()

    if not user or not verify_pw(b.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    audit(db, user, "login", "User logged in")
    db.commit()

    return {
        "access_token": make_token(user),
        "role": user.role
    }


# ---------------- CURRENT USER ----------------

@app.get("/auth/me")
def me(u: User = Depends(current_user)):
    return {
        "id": u.id,
        "email": u.email,
        "role": u.role
    }


# ---------------- USER MANAGEMENT ----------------

class NewUser(BaseModel):
    email: str
    password: str = Field(min_length=8)
    role: str


@app.post("/users", status_code=201)
def create_user(
    b: NewUser,
    db: Session = Depends(get_db),
    a: User = Depends(require("admin"))
):

    if b.role not in ROLES:
        raise HTTPException(
            status_code=422,
            detail=f"Role must be one of {sorted(ROLES)}"
        )

    if db.query(User).filter_by(email=b.email).first():
        raise HTTPException(
            status_code=409,
            detail="Email already exists"
        )

    u = User(
        email=b.email,
        password_hash=hash_pw(b.password),
        role=b.role
    )

    db.add(u)
    audit(db, a, "create_user", b.email)
    db.commit()

    return {
        "id": u.id,
        "email": u.email,
        "role": u.role
    }


@app.get("/users")
def users(
    db: Session = Depends(get_db),
    a: User = Depends(require("admin"))
):
    return [
        {
            "id": u.id,
            "email": u.email,
            "role": u.role
        }
        for u in db.query(User)
    ]


# ---------------- COMPLAINTS ----------------

class ComplaintIn(BaseModel):
    description: str = Field(min_length=5, max_length=5000)
    source: Optional[str] = None
    region: Optional[str] = None
    vendor: Optional[str] = None
    product_batch: Optional[str] = None
    software_release: Optional[str] = None
    status: str = "open"


def ser(c: Complaint):
    d = {
        col.key: getattr(c, col.key)
        for col in Complaint.__table__.columns
    }

    return {
        k: (v.isoformat() if isinstance(v, datetime) else v)
        for k, v in d.items()
    }


@app.post("/complaints", status_code=201)
def add_complaint(
    b: ComplaintIn,
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    if b.status not in {"open", "resolved", "in_progress"}:
        raise HTTPException(
            status_code=422,
            detail="Invalid status"
        )

    c = Complaint(
        **b.model_dump(),
        **nlp.analyse(b.description)
    )

    db.add(c)
    audit(db, u, "add_complaint")
    db.commit()

    return ser(c)


# ---------------- COMPLAINT FILTERING ----------------

def filtered(
    db,
    category,
    region,
    vendor,
    severity,
    status,
    q,
    start,
    end
):

    qs = db.query(Complaint)

    for col, v in [
        (Complaint.category, category),
        (Complaint.region, region),
        (Complaint.vendor, vendor),
        (Complaint.severity, severity),
        (Complaint.status, status)
    ]:

        if v:
            qs = qs.filter(col == v)

    if q:
        qs = qs.filter(
            Complaint.description.ilike(f"%{q}%")
        )

    if start:
        qs = qs.filter(
            Complaint.created_at >= start
        )

    if end:
        qs = qs.filter(
            Complaint.created_at <= end
        )

    return qs


@app.get("/complaints")
def list_complaints(
    category: str = None,
    region: str = None,
    vendor: str = None,
    severity: str = None,
    status: str = None,
    q: str = None,
    start: datetime = None,
    end: datetime = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    qs = filtered(
        db,
        category,
        region,
        vendor,
        severity,
        status,
        q,
        start,
        end
    )

    return {
        "total": qs.count(),
        "items": [
            ser(c)
            for c in qs.order_by(
                Complaint.created_at.desc()
            ).offset(offset).limit(limit)
        ]
    }


# ---------------- CSV TEMPLATE ----------------

TEMPLATE_CSV = (
    "complaint_id,description,source,region,vendor,"
    "product_batch,software_release,created_at\n"
    "C-001,Parcel arrived crushed,web,South,"
    "AcmePack,B-17,v2.3,2026-10-01\n"
)


@app.get("/complaints/template")
def template(u: User = Depends(current_user)):

    return Response(
        TEMPLATE_CSV,
        media_type="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=complaints_template.csv"
        }
    )


# ---------------- CSV IMPORT ----------------

@app.post("/complaints/import")
async def import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "analyst", "manager"))
):

    raw = await file.read()

    if len(raw) > 5_000_000:
        raise HTTPException(
            status_code=413,
            detail="File exceeds 5 MB"
        )

    try:
        df = pd.read_csv(
            io.BytesIO(raw),
            dtype=str
        ).fillna("")

    except Exception:
        raise HTTPException(
            status_code=422,
            detail="File is not a valid CSV"
        )

    if "description" not in df.columns:
        raise HTTPException(
            status_code=422,
            detail="Missing required column: description"
        )

    ok = 0
    errors = []
    dups = 0

    seen = {
        r[0]
        for r in db.query(Complaint.external_id)
        if r[0]
    }

    for i, r in df.iterrows():

        row = i + 2

        desc = r["description"].strip()
        ext = r.get("complaint_id", "").strip() or None

        if len(desc) < 5:
            errors.append({
                "row": row,
                "error": "description too short/empty"
            })
            continue

        if ext and ext in seen:
            dups += 1
            continue

        ts = datetime.utcnow()

        if r.get("created_at", ""):
            try:
                ts = pd.to_datetime(
                    r["created_at"]
                ).to_pydatetime()

            except Exception:
                errors.append({
                    "row": row,
                    "error": "invalid created_at"
                })
                continue

        db.add(
            Complaint(
                external_id=ext,
                description=desc,
                created_at=ts,
                source=r.get("source") or "csv",
                region=r.get("region") or None,
                vendor=r.get("vendor") or None,
                product_batch=r.get("product_batch") or None,
                software_release=r.get("software_release") or None,
                **nlp.analyse(desc)
            )
        )

        if ext:
            seen.add(ext)

        ok += 1

    audit(
        db,
        u,
        "import_csv",
        f"{ok} ok, {len(errors)} errors, {dups} dup"
    )

    db.commit()

    return {
        "imported": ok,
        "duplicates_skipped": dups,
        "invalid_rows": len(errors),
        "errors": errors[:50]
    }


# ---------------- GET COMPLAINT ----------------

@app.get("/complaints/{cid}")
def get_complaint(
    cid: int,
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    c = db.get(Complaint, cid)

    if not c:
        raise HTTPException(
            status_code=404,
            detail="Not found"
        )

    return ser(c)


# ---------------- EDIT COMPLAINT ----------------

@app.put("/complaints/{cid}")
def edit_complaint(
    cid: int,
    b: ComplaintIn,
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "analyst", "manager"))
):

    c = db.get(Complaint, cid)

    if not c:
        raise HTTPException(
            status_code=404,
            detail="Not found"
        )

    for k, v in b.model_dump().items():
        setattr(c, k, v)

    for k, v in nlp.analyse(b.description).items():
        setattr(c, k, v)

    audit(db, u, "edit_complaint", str(cid))
    db.commit()

    return ser(c)


# ---------------- DELETE COMPLAINT ----------------

@app.delete("/complaints/{cid}", status_code=204)
def delete_complaint(
    cid: int,
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "manager"))
):

    c = db.get(Complaint, cid)

    if not c:
        raise HTTPException(
            status_code=404,
            detail="Not found"
        )

    db.delete(c)
    audit(db, u, "delete_complaint", str(cid))
    db.commit()


# ---------------- SIMILAR COMPLAINTS ----------------

@app.get("/complaints/{cid}/similar")
def similar(
    cid: int,
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    rows = db.query(
        Complaint.id,
        Complaint.clean_text
    ).all()

    res = nlp.similar(
        cid,
        [r[0] for r in rows],
        [r[1] for r in rows]
    )

    return {
        "method": "TF-IDF cosine similarity (lexical overlap, not proof of shared cause)",
        "results": res
    }


# ---------------- ANALYSIS / ROOT CAUSE ----------------

@app.post("/analysis/run")
def run_analysis(
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "analyst"))
):

    rows = db.query(Complaint).all()

    if not rows:
        raise HTTPException(
            status_code=422,
            detail="No complaints to analyse"
        )

    df = pd.DataFrame([
        {
            k: getattr(c, k)
            for k in [
                "id",
                "description",
                "clean_text",
                "vendor",
                "region",
                "product_batch",
                "software_release"
            ]
        }
        for c in rows
    ])

    labels, method, sil = nlp.cluster(
        df["clean_text"].tolist()
    )

    db.query(Complaint).update({
        Complaint.cluster_id: None
    })

    db.query(RootCause).delete()
    db.query(Cluster).delete()
    db.flush()

    df["label"] = labels
    out = []

    for lab in sorted(set(labels)):

        mask = df["label"] == lab
        texts = df.loc[mask, "clean_text"].tolist()

        cl = Cluster(
            label=nlp.label_cluster(texts),
            size=int(mask.sum()),
            method=method,
            silhouette=sil
        )

        db.add(cl)
        db.flush()

        res = rootcause.analyse_cluster(
            df,
            mask
        )

        db.add(
            RootCause(
                cluster_id=cl.id,
                **res
            )
        )

        db.query(Complaint).filter(
            Complaint.id.in_(
                df.loc[mask, "id"].tolist()
            )
        ).update(
            {Complaint.cluster_id: cl.id},
            synchronize_session=False
        )

        out.append(cl.id)

    audit(db, u, "run_analysis", method)
    db.commit()

    return {
        "method": method,
        "silhouette": sil,
        "clusters": len(out)
    }


# ---------------- ROOT CAUSES ----------------

@app.get("/rootcauses")
def rootcauses(
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    res = []

    for r in db.query(RootCause).join(Cluster).order_by(
        Cluster.size.desc()
    ):

        d = {
            col.key: getattr(r, col.key)
            for col in RootCause.__table__.columns
        }

        d.update(
            cluster_label=r.cluster.label,
            cluster_size=r.cluster.size,
            method=r.cluster.method,
            silhouette=r.cluster.silhouette
        )

        res.append(d)

    return res


# ---------------- ROOT CAUSE FEEDBACK ----------------

class Review(BaseModel):
    decision: str
    comment: Optional[str] = None
    corrective_action: Optional[str] = None


@app.post("/rootcauses/{rid}/feedback", status_code=201)
def feedback(
    rid: int,
    b: Review,
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "analyst"))
):

    r = db.get(RootCause, rid)

    if not r:
        raise HTTPException(
            status_code=404,
            detail="Not found"
        )

    if b.decision not in {
        "accepted",
        "rejected",
        "needs_review"
    }:

        raise HTTPException(
            status_code=422,
            detail="Invalid decision"
        )

    db.add(
        Feedback(
            root_cause_id=rid,
            reviewer_id=u.id,
            **b.model_dump()
        )
    )

    r.review_status = b.decision

    audit(
        db,
        u,
        "feedback",
        f"{rid}:{b.decision}"
    )

    db.commit()

    return {"ok": True}


# ---------------- FEEDBACK HISTORY ----------------

@app.get("/rootcauses/{rid}/feedback")
def feedback_history(
    rid: int,
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    return [
        {
            "reviewer_id": f.reviewer_id,
            "decision": f.decision,
            "comment": f.comment,
            "corrective_action": f.corrective_action,
            "at": f.created_at.isoformat()
        }

        for f in db.query(Feedback).filter_by(
            root_cause_id=rid
        ).order_by(
            Feedback.created_at.desc()
        )
    ]


# ---------------- DASHBOARD ----------------

def dist(db, col):
    return {
        k or "unknown": v
        for k, v in db.query(
            col,
            func.count()
        ).group_by(col)
    }


@app.get("/dashboard/summary")
def summary(
    db: Session = Depends(get_db),
    u: User = Depends(current_user)
):

    total = db.query(Complaint).count()

    daily = {
        str(d): n
        for d, n in db.query(
            func.date(Complaint.created_at),
            func.count()
        ).group_by(
            func.date(Complaint.created_at)
        ).order_by(
            func.date(Complaint.created_at)
        )
    }

    vals = list(daily.values())
    alerts = []

    if len(vals) >= 8:

        s = pd.Series(vals[:-7])

        thr = (
            s.mean() + 2 * s.std(ddof=0)
            if len(s) > 1
            else None
        )

        recent = list(daily.items())[-7:]

        if thr is not None:

            alerts = [
                {
                    "date": d,
                    "count": n,
                    "baseline_threshold": round(float(thr), 1)
                }

                for d, n in recent
                if n > thr
            ]

    return {
        "total": total,
        "by_status": dist(db, Complaint.status),
        "by_category": dist(db, Complaint.category),
        "by_sentiment": dist(db, Complaint.sentiment),
        "by_severity": dist(db, Complaint.severity),
        "by_vendor": dist(db, Complaint.vendor),
        "by_region": dist(db, Complaint.region),
        "trend": daily,
        "spike_alerts": alerts,
        "spike_baseline": "Daily count > mean + 2·std of earlier days (all but last 7)"
    }


# ---------------- EXPORT CSV ----------------

@app.get("/export/complaints.csv")
def export(
    db: Session = Depends(get_db),
    u: User = Depends(require("admin", "analyst", "manager"))
):

    df = pd.DataFrame([
        ser(c)
        for c in db.query(Complaint)
    ])

    return Response(
        df.to_csv(index=False),
        media_type="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=complaints.csv"
        }
    )
if __name__ == "__main__":
    send_registration_email("shreyaligade0910@gmail.com", "Test User")
