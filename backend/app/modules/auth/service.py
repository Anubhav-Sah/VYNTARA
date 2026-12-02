"""Authentication and token lifecycle business logic."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
    UserResponse,
)


def _issue_token_pair(db: Session, user_id: uuid.UUID) -> TokenPairResponse:
    """Create and persist a new access + refresh token pair."""
    access_token, expires_in = create_access_token(user_id)
    refresh_token, jti, expires_at = create_refresh_token(user_id)

    db.add(
        RefreshToken(
            user_id=user_id,
            token_jti=jti,
            token_hash=hash_token(refresh_token),
            expires_at=expires_at,
        )
    )

    return TokenPairResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
    )


def register_user(db: Session, payload: RegisterRequest) -> AuthResponse:
    """Register a new user account and issue initial tokens."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise ConflictError("An account with this email already exists", code="email_exists")

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    tokens = _issue_token_pair(db, user.id)
    user_dto = UserResponse.model_validate(user)
    db.commit()

    return AuthResponse(user=user_dto, tokens=tokens)


def login_user(db: Session, payload: LoginRequest) -> AuthResponse:
    """Authenticate an existing user by email and password."""
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise UnauthorizedError("Invalid email or password", code="invalid_credentials")
    if not user.is_active:
        raise UnauthorizedError("User account is inactive", code="inactive_user")

    tokens = _issue_token_pair(db, user.id)
    user_dto = UserResponse.model_validate(user)
    db.commit()

    return AuthResponse(user=user_dto, tokens=tokens)


def refresh_tokens(db: Session, raw_refresh_token: str) -> TokenPairResponse:
    """Validate and rotate a refresh token, revoking prior tokens on reuse detection."""
    claims = decode_token(raw_refresh_token, expected_type="refresh")
    jti = claims["jti"]
    user_id = uuid.UUID(claims["sub"])

    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_jti == jti))
    if stored is None or stored.token_hash != hash_token(raw_refresh_token):
        raise UnauthorizedError("Refresh token is invalid", code="invalid_refresh_token")

    now = datetime.now(timezone.utc)
    if stored.revoked_at is not None:
        # Refresh token reuse detected: revoke all active sessions for this user.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise UnauthorizedError("Refresh token has been revoked", code="revoked_refresh_token")

    if stored.expires_at <= now:
        raise UnauthorizedError("Refresh token has expired", code="expired_refresh_token")

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is inactive", code="inactive_user")

    stored.revoked_at = now
    tokens = _issue_token_pair(db, user.id)
    db.commit()
    return tokens


def logout_user(db: Session, raw_refresh_token: str) -> None:
    """Revoke the supplied refresh token if valid and not already revoked."""
    claims = decode_token(raw_refresh_token, expected_type="refresh")
    jti = claims["jti"]
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_jti == jti))
    if stored is not None and stored.token_hash == hash_token(raw_refresh_token) and stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()
