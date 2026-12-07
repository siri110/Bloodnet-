from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.security import decode_token
from app.database.session import get_db
from app.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
        email = payload.get("sub")
        if not email:
            raise credentials_exception
    except InvalidTokenError as exc:
        raise credentials_exception from exc
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active:
        raise credentials_exception
    return user


def require_roles(*roles: UserRole):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return checker


def scoped_hospital_id(requested: int | None, user: User) -> int | None:
    if user.role == UserRole.CENTRAL_ADMIN:
        return requested
    if user.role in {UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN}:
        if requested and requested != user.hospital_id:
            raise HTTPException(status_code=403, detail="Facility administrators can only access their own facility")
        return user.hospital_id
    return requested
