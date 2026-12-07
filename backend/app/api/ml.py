from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.deps import get_current_user, require_roles
from app.database.session import get_db
from app.models import ModelTrainingRun, User
from app.services.forecasting import series_payload, train_and_store, upload_dataset

router = APIRouter(prefix="/api/ml", tags=["ml"])


@router.post("/upload")
def upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    content = file.file.read()
    try:
        result = upload_dataset(db, content, file.filename or "upload.csv")
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/train")
def train(
    horizon: int = Query(14, ge=7, le=30),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.CENTRAL_ADMIN, UserRole.HOSPITAL_ADMIN, UserRole.BLOOD_BANK_ADMIN)),
):
    try:
        run = train_and_store(db, horizon=horizon)
        db.commit()
        return {
            "id": run.id,
            "model_name": run.model_name,
            "horizon_days": run.horizon_days,
            "mae": run.mae,
            "rmse": run.rmse,
            "mape": run.mape,
            "rows_used": run.rows_used,
            "is_sample": True,
        }
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/forecast")
def forecast(
    hospital_id: int | None = None,
    blood_group: str | None = None,
    component: str | None = None,
    horizon: int = 14,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return series_payload(db, hospital_id, blood_group, component, horizon)


@router.get("/metrics")
def metrics(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    run = db.query(ModelTrainingRun).order_by(ModelTrainingRun.id.desc()).first()
    if not run:
        return {"trained": False, "is_sample": True}
    return {
        "trained": True,
        "model_name": run.model_name,
        "horizon_days": run.horizon_days,
        "mae": run.mae,
        "rmse": run.rmse,
        "mape": run.mape,
        "rows_used": run.rows_used,
        "comparison": run.comparison_json,
        "is_sample": True,
        "created_at": run.created_at,
    }
