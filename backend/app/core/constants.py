from enum import StrEnum


class UserRole(StrEnum):
    CENTRAL_ADMIN = "central_admin"
    HOSPITAL_ADMIN = "hospital_admin"
    BLOOD_BANK_ADMIN = "blood_bank_admin"
    DONOR = "donor"
    READ_ONLY = "read_only"


class FacilityType(StrEnum):
    HOSPITAL = "hospital"
    BLOOD_BANK = "blood_bank"


class DonorMatchStatus(StrEnum):
    NOTIFIED = "notified"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    COMPLETED = "completed"


DONATION_COOLDOWN_DAYS = 90


class BloodGroup(StrEnum):
    A_POS = "A+"
    A_NEG = "A-"
    B_POS = "B+"
    B_NEG = "B-"
    AB_POS = "AB+"
    AB_NEG = "AB-"
    O_POS = "O+"
    O_NEG = "O-"


class BloodComponent(StrEnum):
    WHOLE_BLOOD = "whole_blood"
    PRBC = "prbc"
    PLATELETS = "platelets"
    PLASMA = "plasma"


class BatchStatus(StrEnum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    ISSUED = "issued"
    EXPIRED = "expired"
    DISCARDED = "discarded"
    TRANSFERRED = "transferred"


class TransactionType(StrEnum):
    RECEIVE = "receive"
    ISSUE = "issue"
    EXPIRE = "expire"
    DISCARD = "discard"
    TRANSFER_OUT = "transfer_out"
    TRANSFER_IN = "transfer_in"
    RESERVE = "reserve"
    UNRESERVE = "unreserve"


class RequestStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    IN_TRANSIT = "in_transit"
    RECEIVED = "received"
    COMPLETED = "completed"


class StockClass(StrEnum):
    CRITICAL_SHORTAGE = "critical_shortage"
    LOW_STOCK = "low_stock"
    ADEQUATE = "adequate"
    SURPLUS = "surplus"
    EXPIRING_SOON = "expiring_soon"


COMPONENT_LABELS = {
    BloodComponent.WHOLE_BLOOD: "Whole Blood",
    BloodComponent.PRBC: "Packed Red Blood Cells (PRBC)",
    BloodComponent.PLATELETS: "Platelets",
    BloodComponent.PLASMA: "Plasma",
}

# Typical stored-product shelf lives used when expiry is not supplied.
SHELF_LIFE_DAYS = {
    BloodComponent.WHOLE_BLOOD: 35,
    BloodComponent.PRBC: 42,
    BloodComponent.PLATELETS: 5,
    BloodComponent.PLASMA: 365,
}

STORAGE_CONDITIONS = {
    BloodComponent.WHOLE_BLOOD: "2–6°C refrigerated",
    BloodComponent.PRBC: "2–6°C refrigerated",
    BloodComponent.PLATELETS: "20–24°C with continuous agitation",
    BloodComponent.PLASMA: "≤ −18°C frozen",
}

EXPIRING_SOON_DAYS = {
    BloodComponent.WHOLE_BLOOD: 7,
    BloodComponent.PRBC: 7,
    BloodComponent.PLATELETS: 2,
    BloodComponent.PLASMA: 30,
}

# RBC / whole blood recipient compatibility (donor -> recipients).
RBC_COMPATIBILITY: dict[str, set[str]] = {
    "O-": {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"},
    "O+": {"O+", "A+", "B+", "AB+"},
    "A-": {"A-", "A+", "AB-", "AB+"},
    "A+": {"A+", "AB+"},
    "B-": {"B-", "B+", "AB-", "AB+"},
    "B+": {"B+", "AB+"},
    "AB-": {"AB-", "AB+"},
    "AB+": {"AB+"},
}

# Plasma is reverse-ABO compatible.
PLASMA_COMPATIBILITY: dict[str, set[str]] = {
    "AB-": {"A-", "A+", "B-", "B+", "AB-", "AB+", "O-", "O+"},
    "AB+": {"A-", "A+", "B-", "B+", "AB-", "AB+", "O-", "O+"},
    "A-": {"A-", "A+", "O-", "O+"},
    "A+": {"A-", "A+", "O-", "O+"},
    "B-": {"B-", "B+", "O-", "O+"},
    "B+": {"B-", "B+", "O-", "O+"},
    "O-": {"O-", "O+"},
    "O+": {"O-", "O+"},
}


def compatible_recipient_groups(donor_group: str, component: str) -> set[str]:
    if component in {BloodComponent.PRBC, BloodComponent.WHOLE_BLOOD}:
        return RBC_COMPATIBILITY.get(donor_group, {donor_group})
    if component == BloodComponent.PLASMA:
        return PLASMA_COMPATIBILITY.get(donor_group, {donor_group})
    return {donor_group}


# Optimization weights (documented for the operations-management report).
OPTIMIZATION_WEIGHTS = {
    "unmet_demand": 100.0,
    "wastage": 35.0,
    "transport": 0.08,
    "transfer_penalty": 1.5,
}
