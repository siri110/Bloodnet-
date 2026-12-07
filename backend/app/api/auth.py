from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.database.session import get_db
from app.models import Donor, Hospital, User
from app.schemas import DonorRegisterIn, LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_out(db: Session, user: User) -> UserOut:
    name = None
    facility_type = None
    donor_id = None
    if user.hospital_id:
        hospital = db.get(Hospital, user.hospital_id)
        if hospital:
            name = hospital.name
            facility_type = hospital.facility_type
    if user.role == UserRole.DONOR:
        donor = db.query(Donor).filter(Donor.user_id == user.id).first()
        donor_id = donor.id if donor else None
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        hospital_id=user.hospital_id,
        hospital_name=name,
        facility_type=facility_type,
        donor_id=donor_id,
        is_active=user.is_active,
    )


@router.post("/register", response_model=TokenResponse)
def register_donor(payload: DonorRegisterIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists")
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=UserRole.DONOR,
        hospital_id=None,
    )
    db.add(user)
    db.flush()
    donor = Donor(
        user_id=user.id,
        blood_group=payload.blood_group,
        city=payload.city,
        address=payload.address,
        phone=payload.phone,
        latitude=payload.latitude,
        longitude=payload.longitude,
        is_available=payload.is_available,
        is_sample=False,
    )
    db.add(donor)
    db.commit()
    token = create_access_token(user.email, {"role": user.role, "donor_id": donor.id})
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user.email, {"role": user.role, "hospital_id": user.hospital_id})
    return TokenResponse(access_token=token)


@router.post("/token", response_model=TokenResponse)
def login_form(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return TokenResponse(access_token=create_access_token(user.email, {"role": user.role}))


@router.get("/me", response_model=UserOut)
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _user_out(db, user)
