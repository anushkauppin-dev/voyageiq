"""Accounts, login and the authorization rules used by the protected endpoints."""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from datetime import datetime
from typing import Annotated, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.db.models import User
from app.db.session import get_db

router = APIRouter(tags=["accounts"])
Db = Annotated[Session, Depends(get_db)]

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")
Password = Annotated[str, Field(min_length=12, max_length=128)]


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("not a valid email address")
    return value


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)


class Registration(BaseModel):
    email: str
    password: Password

    _email = field_validator("email")(normalize_email)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Seconds")


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: str
    is_active: bool
    created_at: datetime


class UserUpdate(BaseModel):
    role: Optional[Literal["user", "admin"]] = None
    is_active: Optional[bool] = None


class LoginThrottle:
    """Slows down password guessing: after MAX_FAILURES for one client and account, logins are refused
    until the oldest failure is WINDOW_S old. Kept in memory, per server process."""
    MAX_FAILURES = 10
    WINDOW_S = 15 * 60
    MAX_KEYS = 10_000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: "OrderedDict[tuple[str, str], list[float]]" = OrderedDict()

    def wait_s(self, key: tuple[str, str]) -> int:
        with self._lock:
            now = time.monotonic()
            recent = [t for t in self._failures.get(key, []) if now - t < self.WINDOW_S]
            return int(self.WINDOW_S - (now - recent[0])) + 1 if len(recent) >= self.MAX_FAILURES else 0

    def failed(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures[key] = [*self._failures.pop(key, []), time.monotonic()][-self.MAX_FAILURES:]
            while len(self._failures) > self.MAX_KEYS:
                self._failures.popitem(last=False)

    def succeeded(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._failures.pop(key, None)


login_throttle = LoginThrottle()
_bearer = HTTPBearer(auto_error=False, description="Token from POST /auth/login")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def current_user(db: Db, credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(_bearer)]) -> User:
    if credentials is None:
        raise _unauthorized("Log in to use this endpoint.")
    try:
        user_id, version = security.read_access_token(credentials.credentials)
    except security.InvalidToken:
        raise _unauthorized("The access token is invalid or has expired. Log in again.") from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != version:
        raise _unauthorized("The access token is invalid or has expired. Log in again.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def admin_user(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators can do this.")
    return user


def owned(db: Session, model, item_id: int, user: User, write: bool = False):
    """A ship or voyage the user may use. Administrators may read, but not change, those of others.
    Someone else's item is reported as missing, so its existence is not disclosed."""
    item = db.get(model, item_id)
    if item is None or (item.owner_id != user.id and (write or user.role != "admin")):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found.")
    return item


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(body: Registration, db: Db):
    if not settings.allow_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is closed on this server.")
    user = User(email=body.email, password_hash=security.hash_password(body.password), role="user")
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "This email address is already registered.") from None
    return user


@router.post("/auth/login", response_model=TokenResponse)
def login(body: Credentials, request: Request, db: Db):
    email = body.email.strip().lower()
    key = (request.client.host if request.client else "", email)
    if wait := login_throttle.wait_s(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed logins. Try again later.",
                            headers={"Retry-After": str(wait)})
    user = db.scalar(select(User).where(User.email == email))
    valid = security.verify_password(body.password, user.password_hash if user else None)
    if not valid or not user.is_active:
        login_throttle.failed(key)
        raise _unauthorized("Wrong email address or password.")
    login_throttle.succeeded(key)
    return TokenResponse(access_token=security.create_access_token(user),
                         expires_in=settings.access_token_minutes * 60)


@router.get("/auth/me", response_model=UserResponse)
def me(user: CurrentUser):
    return user


@router.post("/auth/logout", status_code=204)
def logout(user: CurrentUser, db: Db) -> None:
    """Invalidates every token of this account, on all devices."""
    user.token_version = User.token_version + 1
    db.commit()


@router.post("/auth/password", status_code=204)
def change_password(body: PasswordChange, user: CurrentUser, db: Db) -> None:
    """Changes the password and invalidates every token of this account."""
    if not security.verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is wrong.")
    user.password_hash = security.hash_password(body.new_password)
    user.token_version = User.token_version + 1
    db.commit()


@router.get("/users", response_model=List[UserResponse], dependencies=[Depends(admin_user)])
def list_users(db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 50, after_id: int = 0):
    return db.scalars(select(User).where(User.id > after_id).order_by(User.id).limit(limit)).all()


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(user_id: int, body: UserUpdate, admin: Annotated[User, Depends(admin_user)], db: Db):
    if user_id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Administrators cannot change their own role or access.")
    changes = body.model_dump(exclude_none=True)
    if changes:
        db.execute(update(User).where(User.id == user_id).values(**changes))
        db.commit()
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return user
