from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    address: Mapped[str] = mapped_column(String(500))
    city: Mapped[str] = mapped_column(String(120), index=True)
    contact_phone: Mapped[str] = mapped_column(String(40))
    contact_email: Mapped[str] = mapped_column(String(255))
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_reserve_units: Mapped[int] = mapped_column(Integer, default=8)
    priority: Mapped[int] = mapped_column(Integer, default=1)
    facility_type: Mapped[str] = mapped_column(String(32), default="hospital", index=True)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    users: Mapped[list["User"]] = relationship(back_populates="hospital")
    batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="hospital")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(40), index=True)
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    hospital: Mapped[Hospital | None] = relationship(back_populates="users")


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(8), index=True)
    component: Mapped[str] = mapped_column(String(32), index=True)
    units: Mapped[int] = mapped_column(Integer)
    collection_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    storage_condition: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32), default="available", index=True)
    reserved_units: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    hospital: Mapped[Hospital] = relationship(back_populates="batches")


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_batches.id"), nullable=True)
    transaction_type: Mapped[str] = mapped_column(String(32), index=True)
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32))
    units: Mapped[int] = mapped_column(Integer)
    related_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("blood_requests.id"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class HistoricalDemand(Base):
    __tablename__ = "historical_demand"
    __table_args__ = (
        UniqueConstraint(
            "hospital_id", "demand_date", "blood_group", "component", "source", name="uq_demand_key"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    demand_date: Mapped[date] = mapped_column(Date, index=True)
    blood_group: Mapped[str] = mapped_column(String(8), index=True)
    component: Mapped[str] = mapped_column(String(32), index=True)
    units: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), default="csv_upload")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ForecastResult(Base):
    __tablename__ = "forecast_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(8), index=True)
    component: Mapped[str] = mapped_column(String(32), index=True)
    forecast_date: Mapped[date] = mapped_column(Date, index=True)
    predicted_units: Mapped[float] = mapped_column(Float)
    horizon_days: Mapped[int] = mapped_column(Integer)
    model_name: Mapped[str] = mapped_column(String(64))
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    mape: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ShortageAlert(Base):
    __tablename__ = "shortage_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(8), index=True)
    component: Mapped[str] = mapped_column(String(32), index=True)
    classification: Mapped[str] = mapped_column(String(40), index=True)
    usable_units: Mapped[int] = mapped_column(Integer)
    forecasted_demand: Mapped[float] = mapped_column(Float)
    safety_stock: Mapped[float] = mapped_column(Float)
    expected_incoming: Mapped[int] = mapped_column(Integer)
    potential_shortage: Mapped[float] = mapped_column(Float)
    surplus_units: Mapped[float] = mapped_column(Float)
    expiring_soon_units: Mapped[int] = mapped_column(Integer)
    forecast_period_days: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BloodRequest(Base):
    __tablename__ = "blood_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requesting_hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    suggested_source_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    assigned_source_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32))
    units_requested: Mapped[int] = mapped_column(Integer)
    urgency: Mapped[str] = mapped_column(String(32), default="routine")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class BloodTransfer(Base):
    __tablename__ = "blood_transfers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("blood_requests.id"), nullable=True)
    optimization_result_id: Mapped[int | None] = mapped_column(ForeignKey("optimization_results.id"), nullable=True)
    source_hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    destination_hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32))
    units: Mapped[int] = mapped_column(Integer)
    batch_codes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class OptimizationRun(Base):
    __tablename__ = "optimization_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    weights_json: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    results: Mapped[list["OptimizationResult"]] = relationship(back_populates="run")


class OptimizationResult(Base):
    __tablename__ = "optimization_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("optimization_runs.id"), index=True)
    source_hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"))
    destination_hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"))
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32))
    recommended_units: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    distance_km: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(32), default="pending")

    run: Mapped[OptimizationRun] = relationship(back_populates="results")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ModelTrainingRun(Base):
    __tablename__ = "model_training_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_name: Mapped[str] = mapped_column(String(64))
    horizon_days: Mapped[int] = mapped_column(Integer)
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    mape: Mapped[float | None] = mapped_column(Float, nullable=True)
    comparison_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    rows_used: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Donor(Base):
    __tablename__ = "donors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    blood_group: Mapped[str] = mapped_column(String(8), index=True)
    city: Mapped[str] = mapped_column(String(120), index=True)
    address: Mapped[str] = mapped_column(String(500), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    last_donation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_donations: Mapped[int] = mapped_column(Integer, default=0)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped[User] = relationship()


class DonationRecord(Base):
    __tablename__ = "donation_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    donor_id: Mapped[int] = mapped_column(ForeignKey("donors.id"), index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("blood_requests.id"), nullable=True)
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32), default="whole_blood")
    units: Mapped[int] = mapped_column(Integer, default=1)
    donation_date: Mapped[date] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DonorMatch(Base):
    __tablename__ = "donor_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("blood_requests.id"), index=True)
    donor_id: Mapped[int] = mapped_column(ForeignKey("donors.id"), index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    blood_group: Mapped[str] = mapped_column(String(8))
    component: Mapped[str] = mapped_column(String(32))
    distance_km: Mapped[float] = mapped_column(Float, default=0.0)
    match_score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="notified", index=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
