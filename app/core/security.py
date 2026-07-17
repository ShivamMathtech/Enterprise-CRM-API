import hashlib
import secrets
from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from app.core.config import get_settings

settings = get_settings()
ph = PasswordHasher()


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return ph.verify(hashed, password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: str, platform_role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": user_id,
            "platform_role": platform_role,
            "type": "access",
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_minutes),
        },
        settings.secret_key,
        algorithm="HS256",
    )


def create_refresh_token(user_id: str, family_id: str | None = None):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "type": "refresh",
        "jti": secrets.token_hex(16),
        "family": family_id or secrets.token_hex(16),
        "iat": now,
        "exp": now + timedelta(days=settings.refresh_token_days),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, payload


def decode_token(token: str):
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
