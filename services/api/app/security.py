"""Authentification : mots de passe bcrypt, jetons JWT signés (HS256), rôles viewer / operator."""
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.config import settings

oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/token")
ROLES = {"viewer": 1, "operator": 2}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def create_token(username: str, role: str, secret: str | None = None, ttl_min: int | None = None) -> str:
    now = datetime.now(UTC)
    payload = {"sub": username, "role": role, "iat": now,
               "exp": now + timedelta(minutes=ttl_min or settings.jwt_ttl_min)}
    return jwt.encode(payload, secret or settings.jwt_secret, algorithm="HS256")


def decode_token(token: str, secret: str | None = None) -> dict:
    try:
        return jwt.decode(token, secret or settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "jeton expiré") from e
    except jwt.InvalidTokenError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "jeton invalide") from e


def require_role(minimum: str):
    def checker(token: str = Depends(oauth2)) -> dict:
        claims = decode_token(token)
        if ROLES.get(claims.get("role"), 0) < ROLES[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"rôle « {minimum} » requis")
        return claims
    return checker
