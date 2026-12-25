"""Generate a reproducible synthetic historical blood demand dataset for
12 Bengaluru hospitals from 2024-01-01 to 2026-09-30.

Output columns:
    hospital_name, city, blood_group, component, date_of_collection,
    used_date, demand_units, is_synthetic

All rows are explicitly labelled `is_synthetic=True` so they are never
mistaken for real clinical/hospital records. The column `used_date` is
accepted directly by BloodNet's ML upload pipeline (`/api/ml/upload`).

Usage (run from `backend/`):
    python scripts/generate_bengaluru_data.py
"""

from __future__ import annotations

import argparse
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "datasets" / "bengaluru_blood_demand_2024_2026_09.csv"

START_DATE = date(2024, 1, 1)
END_DATE = date(2026, 9, 30)

# (name, base_daily_units, prbc_w, whole_w, platelets_w, plasma_w)
HOSPITALS: list[tuple[str, float, float, float, float, float]] = [
    ("Aster RV Hospital", 12.0, 0.48, 0.14, 0.22, 0.16),
    ("Manipal Hospitals Jayanagar", 11.0, 0.46, 0.16, 0.22, 0.16),
    ("Apollo Speciality Hospital, Jayanagar", 10.0, 0.46, 0.16, 0.22, 0.16),
    ("Apollo Hospitals, Bannerghatta Road", 16.0, 0.45, 0.15, 0.23, 0.17),
    ("Fortis Hospital, Bannerghatta Road", 15.0, 0.46, 0.14, 0.23, 0.17),
    ("Sagar Hospitals, Jayanagar", 10.5, 0.46, 0.18, 0.20, 0.16),
    ("United Hospital", 8.0, 0.45, 0.20, 0.19, 0.16),
    ("Jayadeva Institute of Cardiology", 18.0, 0.52, 0.12, 0.14, 0.22),
    ("NIMHANS", 15.5, 0.44, 0.16, 0.20, 0.20),
    ("Kidwai Memorial Institute of Oncology", 19.0, 0.42, 0.10, 0.32, 0.16),
    ("Victoria Hospital", 24.0, 0.44, 0.24, 0.17, 0.15),
    ("M.S. Ramaiah Memorial Hospital", 17.5, 0.46, 0.16, 0.21, 0.17),
]

# Approximate Indian ABO/Rh distribution weights
BLOOD_GROUP_WEIGHTS: dict[str, float] = {
    "O+": 0.365,
    "B+": 0.315,
    "A+": 0.210,
    "AB+": 0.065,
    "O-": 0.015,
    "B-": 0.013,
    "A-": 0.012,
    "AB-": 0.005,
}

# Realistic collection-to-usage age (in days) respecting component shelf lives
AGE_RANGES: dict[str, tuple[int, int]] = {
    "platelets": (1, 4),     # 5-day shelf life
    "whole_blood": (3, 28),  # 35-day shelf life
    "prbc": (3, 35),         # 42-day shelf life
    "plasma": (7, 120),      # 365-day frozen shelf life
}


def _poisson(rng: random.Random, lam: float) -> int:
    """Knuth Poisson sampler (no numpy dependency required)."""
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    l_val = math.exp(-lam)
    k = 0
    p = 1.0
    while p > l_val:
        k += 1
        p *= rng.random()
    return k - 1


def _seasonality(day: date, component: str) -> float:
    # Mild annual wave + monsoon/post-monsoon platelet bump (Aug-Nov in Bengaluru)
    doy = day.timetuple().tm_yday
    base = 1.0 + 0.08 * math.sin(2 * math.pi * (doy - 180) / 365.0)
    if component == "platelets" and day.month in (8, 9, 10, 11):
        base *= 1.32
    # Weekend dip (elective surgeries drop slightly on Sundays)
    if day.weekday() == 6:
        base *= 0.80
    elif day.weekday() == 5:
        base *= 0.92
    # Gentle year-over-year growth from 2024 to 2026
    years_elapsed = (day - START_DATE).days / 365.25
    base *= 1.0 + 0.04 * years_elapsed
    return base


def generate(output_path: Path, seed: int = 42) -> tuple[int, int]:
    rng = random.Random(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    groups = list(BLOOD_GROUP_WEIGHTS.keys())
    group_weights = [BLOOD_GROUP_WEIGHTS[g] for g in groups]

    total_rows = 0
    total_units = 0
    days = (END_DATE - START_DATE).days + 1

    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "hospital_name",
                "city",
                "blood_group",
                "component",
                "date_of_collection",
                "used_date",
                "demand_units",
                "is_synthetic",
            ]
        )
        for name, base_daily, w_prbc, w_wb, w_plt, w_pls in HOSPITALS:
            comp_weights = [
                ("prbc", w_prbc),
                ("whole_blood", w_wb),
                ("platelets", w_plt),
                ("plasma", w_pls),
            ]
            for offset in range(days):
                used_date = START_DATE + timedelta(days=offset)
                for comp, cw in comp_weights:
                    lam_comp = base_daily * cw * _seasonality(used_date, comp)
                    total_for_comp = _poisson(rng, lam_comp)
                    if total_for_comp <= 0:
                        continue
                    # Allocate units across blood groups using realistic Indian prevalence
                    counts: dict[str, int] = {}
                    for g in rng.choices(groups, weights=group_weights, k=total_for_comp):
                        counts[g] = counts.get(g, 0) + 1
                    min_age, max_age = AGE_RANGES[comp]
                    for bg, units in counts.items():
                        age_days = rng.randint(min_age, max_age)
                        collection_date = used_date - timedelta(days=age_days)
                        writer.writerow(
                            [
                                name,
                                "Bengaluru",
                                bg,
                                comp,
                                collection_date.isoformat(),
                                used_date.isoformat(),
                                units,
                                "True",
                            ]
                        )
                        total_rows += 1
                        total_units += units
    return total_rows, total_units


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic Bengaluru blood demand history.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rows, units = generate(args.output, seed=args.seed)
    size_mb = args.output.stat().st_size / (1024 * 1024)
    print(f"Generated {rows:,} rows ({units:,} total units) across {len(HOSPITALS)} hospitals")
    print(f"Date range: {START_DATE.isoformat()} to {END_DATE.isoformat()}")
    print(f"Saved to: {args.output} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
