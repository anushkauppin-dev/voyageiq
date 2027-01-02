"""Password hashing and access tokens."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

import jwt

from app.core.config import settings
from app.db.models import User, utcnow

logger = logging.getLogger(__name__)

# OWASP-recommended scrypt parameters (16 MB per hash).
_N, _R, _P = 2 ** 14, 8, 5
_ALGORITHM = "HS256"
_ISSUER = "voyageiq"

_secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else secrets.token_urlsafe(48)


class InvalidToken(Exception):
    """Missing, malformed, forged or expired token."""


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    return "$".join(["scrypt", str(_N), str(_R), str(_P), base64.b64encode(salt).decode(),
                     base64.b64encode(digest).decode()])


# Checked when the account does not exist, so the answer takes as long as for a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    _, n, r, p, salt, digest = (stored or _DUMMY_HASH).split("$")
    computed = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(computed, base64.b64decode(digest)) and stored is not None


def create_access_token(user: User) -> str:
    now = utcnow()
    return jwt.encode({"iss": _ISSUER, "sub": str(user.id), "ver": user.token_version, "iat": now,
                       "exp": now + timedelta(minutes=settings.access_token_minutes)}, _secret, algorithm=_ALGORITHM)


def read_access_token(token: str) -> tuple[int, int]:
    """(user id, token version) of a valid token. The role is not in the token: it is read from
    the database for every request, so changing it takes effect at once."""
    try:
        # A fixed algorithm list: the token's own "alg" header must never choose how it is checked.
        claims = jwt.decode(token, _secret, algorithms=[_ALGORITHM], issuer=_ISSUER,
                            options={"require": ["exp", "iat", "iss", "sub", "ver"]})
        return int(claims["sub"]), int(claims["ver"])
    except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
        raise InvalidToken from exc
