from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.core.constants import BloodComponent, BloodGroup, UserRole


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: UserRole
    hospital_id: int | None
    hospital_name: str | None = None
    is_active: bool

    class Config:
        from_attributes = True


class HospitalOut(BaseModel):
    id: int
    code: str
    name: str
    address: str
    city: str
    contact_phone: str
    contact_email: str
    latitude: float | None
    longitude: float | None
    min_reserve_units: int
    priority: int
    is_sample: bool
    is_active: bool

    class Config:
        from_attributes = True


class HospitalSummary(HospitalOut):
    total_units: int = 0
    shortage_count: int = 0
    surplus_count: int = 0
    status: str = "adequate"


class ReceiveStockIn(BaseModel):
    hospital_id: int | None = None
    blood_group: BloodGroup
    component: BloodComponent
    units: int = Field(gt=0)
    collection_date: date
    expiry_date: date | None = None
    notes: str | None = None


class IssueStockIn(BaseModel):
    hospital_id: int | None = None
    blood_group: BloodGroup
    component: BloodComponent
    units: int = Field(gt=0)
    notes: str | None = None


class ExpireDiscardIn(BaseModel):
    hospital_id: int | None = None
    batch_id: int
    units: int | None = Field(default=None, gt=0)
    notes: str | None = None


class BatchOut(BaseModel):
    id: int
    batch_code: str
    hospital_id: int
    hospital_name: str | None = None
    blood_group: str
    component: str
    units: int
    reserved_units: int
    usable_units: int
    collection_date: date
    expiry_date: date
    days_to_expiry: int
    storage_condition: str
    status: str
    expiring_soon: bool

    class Config:
        from_attributes = True


class TransactionOut(BaseModel):
    id: int
    hospital_id: int
    hospital_name: str | None = None
    transaction_type: str
    blood_group: str
    component: str
    units: int
    notes: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class RequestIn(BaseModel):
    hospital_id: int | None = None
    blood_group: BloodGroup
    component: BloodComponent
    units_requested: int = Field(gt=0)
    urgency: Literal["routine", "urgent", "critical"] = "routine"
    notes: str | None = None


class RequestActionIn(BaseModel):
    source_hospital_id: int | None = None
    notes: str | None = None


class RequestOut(BaseModel):
    id: int
    requesting_hospital_id: int
    requesting_hospital_name: str | None = None
    assigned_source_hospital_id: int | None
    assigned_source_hospital_name: str | None = None
    suggested_source_hospital_id: int | None
    suggested_source_hospital_name: str | None = None
    blood_group: str
    component: str
    units_requested: int
    urgency: str
    status: str
    notes: str | None
    created_at: datetime


class OptimizationRow(BaseModel):
    id: int
    source_hospital: str
    destination_hospital: str
    blood_group: str
    component: str
    recommended_units: int
    reason: str
    distance_km: float
    status: str


class OptimizationRunOut(BaseModel):
    id: int
    objective_value: float | None
    weights: dict
    created_at: datetime
    results: list[OptimizationRow]


class ForecastPoint(BaseModel):
    date: date
    actual: float | None = None
    predicted: float | None = None


class ForecastSeriesOut(BaseModel):
    hospital_id: int | None
    hospital_name: str | None
    blood_group: str
    component: str
    model_name: str
    horizon_days: int
    mae: float | None
    rmse: float | None
    mape: float | None
    is_sample: bool
    history: list[ForecastPoint]
    forecast: list[ForecastPoint]


class AlertOut(BaseModel):
    id: int
    hospital_id: int
    hospital_name: str
    blood_group: str
    component: str
    classification: str
    usable_units: int
    forecasted_demand: float
    safety_stock: float
    expected_incoming: int
    potential_shortage: float
    surplus_units: float
    expiring_soon_units: int
    forecast_period_days: int
    created_at: datetime


class DashboardOverview(BaseModel):
    is_sample: bool = True
    total_hospitals: int
    total_available_units: int
    hospitals_facing_shortages: int
    hospitals_with_surplus: int
    units_expiring_soon: int
    pending_requests: int
    last_inventory_update: datetime | None
    group_distribution: list[dict]
    component_distribution: list[dict]
    hospital_comparison: list[dict]
    actual_vs_predicted: list[dict]
    monthly_consumption: list[dict]
    wastage_trends: list[dict]
    live_status: list[dict]


class NotificationOut(BaseModel):
    id: int
    title: str
    message: str
    is_read: bool
    created_at: datetime
