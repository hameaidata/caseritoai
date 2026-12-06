import hashlib
import uuid
from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
import bcrypt
from app.core.config import settings

ALGORITHM = "HS256"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    # [v2] jti = identificador único del token. Sin él, dos logins del mismo
    # usuario en el mismo segundo (doble toque en "Ingresar") producían
    # EXACTAMENTE el mismo JWT → mismo token_hash → violación de unicidad en
    # sesiones_usuario → error 500. Los tokens viejos sin jti siguen siendo válidos.
    to_encode.setdefault("jti", uuid.uuid4().hex)
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def hash_token(token: str) -> str:
    """[v2] SHA-256 del JWT: así se identifica una sesión en Postgres
    (sesiones_usuario.token_hash) y en Redis, sin guardar el token en claro."""
    return hashlib.sha256(token.encode()).hexdigest()


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
