from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.constants import BloodComponent, BloodGroup, FacilityType, UserRole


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
    facility_type: str | None = None
    donor_id: int | None = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class HospitalCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=255)
    address: str = Field(min_length=2, max_length=500)
    city: str = Field(min_length=2, max_length=120)
    contact_phone: str = Field(min_length=3, max_length=40)
    contact_email: EmailStr
    latitude: float | None = None
    longitude: float | None = None
    min_reserve_units: int = Field(default=8, ge=0)
    priority: int = Field(default=2, ge=1, le=5)
    facility_type: FacilityType = FacilityType.HOSPITAL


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
    facility_type: str = "hospital"
    is_sample: bool
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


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
    total_blood_banks: int = 0
    total_donors: int = 0
    active_donors: int = 0
    total_available_units: int
    hospitals_facing_shortages: int
    hospitals_with_surplus: int
    units_expiring_soon: int
    pending_requests: int
    emergency_requests: int = 0
    active_transfers: int = 0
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


class DonorRegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    blood_group: BloodGroup
    city: str = Field(min_length=2, max_length=120)
    address: str = ""
    phone: str = ""
    latitude: float | None = None
    longitude: float | None = None
    is_available: bool = True


class DonorUpdateIn(BaseModel):
    blood_group: BloodGroup | None = None
    city: str | None = None
    address: str | None = None
    phone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_available: bool | None = None


class DonorOut(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: str
    blood_group: str
    city: str
    address: str
    phone: str
    latitude: float | None
    longitude: float | None
    is_available: bool
    is_eligible: bool
    days_until_eligible: int
    last_donation_date: date | None
    total_donations: int
    is_sample: bool


class DonationRecordOut(BaseModel):
    id: int
    donor_id: int
    hospital_id: int
    hospital_name: str | None = None
    request_id: int | None
    blood_group: str
    component: str
    units: int
    donation_date: date
    notes: str | None


class DonorMatchOut(BaseModel):
    id: int
    request_id: int
    donor_id: int
    donor_name: str
    donor_blood_group: str
    donor_city: str
    donor_phone: str
    hospital_id: int
    hospital_name: str
    hospital_city: str
    blood_group: str
    component: str
    urgency: str
    units_requested: int
    distance_km: float
    match_score: float
    status: str
    responded_at: datetime | None
    created_at: datetime


class DonorRespondIn(BaseModel):
    decision: Literal["accepted", "declined"]


class TransferOut(BaseModel):
    id: int
    request_id: int | None
    optimization_result_id: int | None
    source_hospital_id: int
    source_hospital_name: str
    destination_hospital_id: int
    destination_hospital_name: str
    blood_group: str
    component: str
    units: int
    batch_codes: str | None
    status: str
    created_at: datetime
    dispatched_at: datetime | None
    received_at: datetime | None


class LocationRiskOut(BaseModel):
    city: str
    facilities: int
    usable_units: int
    forecasted_demand: float
    shortage_units: float
    surplus_units: float
    expiring_soon_units: int
    top_demand_group: str | None
    risk_level: str
