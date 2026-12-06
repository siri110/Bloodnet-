from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.deps import get_current_user
from app.database.session import get_db
from app.models import Notification, User
from app.schemas import NotificationOut

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = db.query(Notification)
    if user.role == UserRole.HOSPITAL_ADMIN:
        query = query.filter((Notification.hospital_id == user.hospital_id) | (Notification.hospital_id.is_(None)))
    return query.order_by(Notification.created_at.desc()).limit(40).all()


@router.post("/{note_id}/read")
def mark_read(note_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(Notification, note_id)
    if not row:
        raise HTTPException(status_code=404, detail="Notification not found")
    if user.role == UserRole.HOSPITAL_ADMIN and row.hospital_id not in {None, user.hospital_id}:
        raise HTTPException(status_code=403, detail="Not allowed to modify this notification")
    row.is_read = True
    db.commit()
    return {"ok": True}
