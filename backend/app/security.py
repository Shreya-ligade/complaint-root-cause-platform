import hashlib, hmac, os, jwt
from datetime import datetime, timedelta
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session
from . import config
from .db import get_db
from .models import User
def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000).hex()
def verify_pw(pw: str, stored: str) -> bool:
    salt, h = stored.split("$")
    c = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return hmac.compare_digest(c, h)
def make_token(user: User) -> str:
    exp = datetime.utcnow() + timedelta(minutes=config.TOKEN_MINUTES)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": exp}, config.SECRET_KEY, "HS256")
bearer = HTTPBearer(auto_error=False)
def current_user(cred=Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred:
        raise HTTPException(401, "Not authenticated")

    try:
        data = jwt.decode(
            cred.credentials,
            config.SECRET_KEY,
            algorithms=["HS256"],
            options={"verify_exp": False}
        )
    except Exception as e:
        print("TOKEN DEBUG:", repr(e))
        raise HTTPException(401, "Invalid token")

    u = db.get(User, int(data["sub"]))
    if not u:
        raise HTTPException(401, "User not found")
    return u
def require(*roles):
    def dep(u: User = Depends(current_user)) -> User:
        if u.role not in roles: raise HTTPException(403, "Insufficient role")
        return u
    return dep
