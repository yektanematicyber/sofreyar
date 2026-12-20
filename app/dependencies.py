from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy.orm import Session

from app.auth import decode_access_token
from app.database import get_db
from app.exceptions import AppException
from app.models import RevokedToken, User

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> AppException:
    return AppException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        error_code="UNAUTHORIZED",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise _unauthorized("Authentication required")

    token = credentials.credentials

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
        token_ver = int(payload.get("ver", 0))
        jti = payload.get("jti")
    except (InvalidTokenError, ValueError, TypeError, KeyError) as err:
        raise _unauthorized("Invalid or expired token") from err

    if isinstance(jti, str) and jti:
        revoked = db.get(RevokedToken, jti)
        if isinstance(revoked, RevokedToken):
            raise _unauthorized("Token has been revoked")

    user = db.get(User, user_id)

    if user is None:
        raise _unauthorized("User not found")

    if isinstance(user.token_version, int) and token_ver != user.token_version:
        raise _unauthorized("Session has been invalidated")

    return user
