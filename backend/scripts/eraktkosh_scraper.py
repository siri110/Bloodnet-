"""e-RaktKosh public blood stock availability collector for BloodNet.

Collects stock availability snapshots from:
    https://eraktkosh.mohfw.gov.in/BLDAHIMS/bloodbank/stockAvailability.cnt

Important notes:
- This script only reads publicly accessible HTML pages and stops immediately
  if the server returns a block, WAF challenge, login prompt, or CAPTCHA.
  It does NOT bypass any access control or anti-bot mechanism.
- Because e-RaktKosh displays *current* available stock rather than historical
  daily demand logs, run this script periodically (e.g. once daily) to build
  `datasets/eraktkosh_stock_history.csv`. Once 2+ dates are collected, the
  script derives net daily outflow (`max(prev_units - curr_units, 0)`) in
  BloodNet's upload CSV schema so it can be used to train forecasting models.
- If the live page requires interactive dropdown filters or JavaScript
  rendering in your browser, save the rendered page as HTML and pass
  `--from-html path/to/saved_page.html`.

Usage examples (run from the `backend/` directory):
    # Fetch live public page and save snapshot
    python scripts/eraktkosh_scraper.py

    # Parse a browser-saved HTML file
    python scripts/eraktkosh_scraper.py --from-html ../datasets/saved_eraktkosh.html

    # Export derived daily demand CSV from accumulated snapshots
    python scripts/eraktkosh_scraper.py --from-html ../datasets/saved_eraktkosh.html --export-demand

    # Ingest derived demand into BloodNet DB (and optionally register new blood banks)
    python scripts/eraktkosh_scraper.py --from-html ../datasets/saved_eraktkosh.html --export-demand --ingest --register-facilities
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

import httpx

SOURCE_URL = "https://eraktkosh.mohfw.gov.in/BLDAHIMS/bloodbank/stockAvailability.cnt"
DEFAULT_DATASETS_DIR = Path(__file__).resolve().parents[2] / "datasets"

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
BLOOD_GROUP_PATTERN = re.compile(
    r"\b(AB|A|B|O)\s*([+-])\s*(?:Ve|ve|VE)?\s*[:=-]?\s*(\d+)\b"
)
COMPONENT_ALIASES = {
    "whole blood": "whole_blood",
    "whole_blood": "whole_blood",
    "packed red blood cells": "prbc",
    "prbc": "prbc",
    "single donor platelet": "platelets",
    "random donor platelet": "platelets",
    "platelets": "platelets",
    "platelet": "platelets",
    "fresh frozen plasma": "plasma",
    "ffp": "plasma",
    "plasma": "plasma",
}
GATE_MARKERS = (
    "captcha",
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "cloudflare",
    "verify you are human",
    "access denied",
    "bot protection",
)


class _TableParser(HTMLParser):
    """Lightweight stdlib HTML table extractor with zero extra dependencies."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_table = 0
        self._in_row = False
        self._in_cell = False
        self._current_table: list[list[str]] = []
        self._current_row: list[str] = []
        self._cell_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag == "table":
            self._in_table += 1
            if self._in_table == 1:
                self._current_table = []
        elif tag == "tr" and self._in_table == 1:
            self._in_row = True
            self._current_row = []
        elif tag in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cell_parts = []
        elif tag == "br" and self._in_cell:
            self._cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("td", "th") and self._in_cell:
            text = re.sub(r"\s+", " ", "".join(self._cell_parts)).strip()
            self._current_row.append(text)
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if any(cell for cell in self._current_row):
                self._current_table.append(self._current_row)
            self._in_row = False
        elif tag == "table" and self._in_table > 0:
            if self._in_table == 1 and self._current_table:
                self.tables.append(self._current_table)
            self._in_table -= 1

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)


def _normalize_component(raw: str, default: str = "prbc") -> str:
    lowered = raw.strip().lower()
    for alias, normalized in COMPONENT_ALIASES.items():
        if alias in lowered:
            return normalized
    return default


def _parse_availability_cell(text: str, default_component: str = "prbc") -> list[tuple[str, str, int]]:
    """Extract (blood_group, component, units) pairs from an e-RaktKosh cell."""
    if not text or "not available" in text.lower():
        return []
    component = _normalize_component(text, default=default_component)
    results: list[tuple[str, str, int]] = []
    for match in BLOOD_GROUP_PATTERN.finditer(text):
        group = f"{match.group(1)}{match.group(2)}"
        if group in BLOOD_GROUPS:
            results.append((group, component, int(match.group(3))))
    return results


def check_for_access_gate(html: str) -> str | None:
    lowered = html.lower()
    for marker in GATE_MARKERS:
        if marker in lowered:
            return marker
    return None


def fetch_stock_html(url: str = SOURCE_URL, timeout: float = 30.0) -> str:
    headers = {
        "User-Agent": "BloodNetAcademicProject/1.0 (+https://eraktkosh.mohfw.gov.in/)",
        "Accept": "text/html,application/xhtml+xml",
    }
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        response = client.get(url)
        response.raise_for_status()
        html = response.text
    marker = check_for_access_gate(html)
    if marker:
        raise RuntimeError(
            f"Access gate or anti-bot marker detected ('{marker}'). "
            "Stopping without bypassing. Use --from-html with a browser-saved page instead."
        )
    return html


def parse_stock_html(
    html: str,
    snapshot_date: date,
    default_component: str = "prbc",
    default_city: str = "India",
) -> list[dict]:
    """Parse stock availability tables into normalized snapshot rows."""
    parser = _TableParser()
    parser.feed(html)

    records: list[dict] = []
    for table in parser.tables:
        if len(table) < 2:
            continue
        # Some DataTables exports render the column labels in the last (tfoot) row.
        first_lower = [h.lower() for h in table[0]]
        last_lower = [h.lower() for h in table[-1]]

        def _is_stock_header(cells: list[str]) -> bool:
            has_bank = any("blood bank" in h or "centre" in h or "hospital" in h for h in cells)
            has_avail = any("availability" in h or "available" in h or "stock" in h for h in cells)
            return has_bank and has_avail

        if _is_stock_header(first_lower):
            header = first_lower
            data_rows = table[1:]
        elif _is_stock_header(last_lower):
            header = last_lower
            data_rows = table[:-1]
        else:
            continue

        bank_idx = next(
            (i for i, h in enumerate(header) if "blood bank" in h or "centre" in h or "hospital" in h),
            0,
        )
        avail_idx = next(
            (i for i, h in enumerate(header) if "availability" in h or "available" in h or "stock" in h),
            min(2, len(header) - 1),
        )
        type_idx = next((i for i, h in enumerate(header) if "type" in h or "component" in h), None)
        city_idx = next((i for i, h in enumerate(header) if "city" in h or "district" in h), None)

        for row in data_rows:
            if len(row) <= max(bank_idx, avail_idx):
                continue
            raw_bank = row[bank_idx].strip()
            if not raw_bank:
                continue
            bank_name = raw_bank.split(",")[0].strip()
            city = (
                row[city_idx].strip()
                if city_idx is not None and city_idx < len(row) and row[city_idx].strip()
                else default_city
            )
            row_component = (
                _normalize_component(row[type_idx], default=default_component)
                if type_idx is not None and type_idx < len(row)
                else default_component
            )
            pairs = _parse_availability_cell(row[avail_idx], default_component=row_component)
            for group, component, units in pairs:
                records.append(
                    {
                        "date": snapshot_date.isoformat(),
                        "blood_bank_name": bank_name,
                        "city": city,
                        "blood_group": group,
                        "component": component,
                        "available_units": units,
                        "source": "eraktkosh_scrape",
                    }
                )
    return records


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    row_list = list(rows)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(row_list)
    return len(row_list)


def merge_history(history_path: Path, new_rows: list[dict]) -> list[dict]:
    """Merge new snapshot rows into the cumulative history CSV, deduplicating by key."""
    merged: dict[tuple[str, str, str, str], dict] = {}
    if history_path.exists():
        with history_path.open("r", newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                key = (row["date"], row["blood_bank_name"], row["blood_group"], row["component"])
                merged[key] = row
    for row in new_rows:
        key = (row["date"], row["blood_bank_name"], row["blood_group"], row["component"])
        merged[key] = {k: str(v) for k, v in row.items()}

    ordered = sorted(merged.values(), key=lambda r: (r["date"], r["blood_bank_name"], r["blood_group"], r["component"]))
    fieldnames = ["date", "blood_bank_name", "city", "blood_group", "component", "available_units", "source"]
    write_csv(history_path, fieldnames, ordered)
    return ordered


def derive_daily_demand(history_rows: list[dict]) -> list[dict]:
    """Derive net daily outflow (`max(prev_units - curr_units, 0)`) across snapshot dates."""
    by_series: dict[tuple[str, str, str], list[tuple[str, int]]] = {}
    for row in history_rows:
        key = (row["blood_bank_name"], row["blood_group"], row["component"])
        by_series.setdefault(key, []).append((row["date"], int(float(row["available_units"]))))

    demand_rows: list[dict] = []
    for (bank_name, group, component), points in by_series.items():
        points.sort(key=lambda item: item[0])
        for i in range(1, len(points)):
            _, prev_units = points[i - 1]
            curr_date, curr_units = points[i]
            issued = max(prev_units - curr_units, 0)
            demand_rows.append(
                {
                    "date": curr_date,
                    "hospital_id": "",
                    "blood_bank_name": bank_name,
                    "blood_group": group,
                    "component": component,
                    "issued_units": issued,
                }
            )
    demand_rows.sort(key=lambda r: (r["date"], r["blood_bank_name"], r["blood_group"], r["component"]))
    return demand_rows


def _facility_code(name: str) -> str:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:6].upper()
    return f"ERK-{digest}"


def ingest_demand_into_db(
    demand_csv: Path,
    *,
    register_facilities: bool = False,
    retrain: bool = False,
    horizon: int = 14,
) -> tuple[int, int]:
    """Load derived demand CSV into BloodNet's database using existing services."""
    backend_dir = Path(__file__).resolve().parents[1]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from app.database.session import Base, SessionLocal, engine
    from app.ml.pipeline import aggregate_demand, load_demand_frame
    from app.models import Hospital
    from app.services.forecasting import ingest_dataframe, train_and_store

    Base.metadata.create_all(bind=engine)
    content = demand_csv.read_bytes()
    df = load_demand_frame(content, demand_csv.name)
    created_facilities = 0

    with SessionLocal() as db:
        if register_facilities:
            existing_names = {h.name.lower() for h in db.query(Hospital).all()}
            for name in sorted(df["hospital_name"].dropna().unique()):
                if str(name).lower() in existing_names:
                    continue
                db.add(
                    Hospital(
                        code=_facility_code(str(name)),
                        name=str(name),
                        address="Imported from e-RaktKosh snapshot",
                        city="India",
                        contact_phone="",
                        contact_email="",
                        latitude=None,
                        longitude=None,
                        min_reserve_units=8,
                        priority=2,
                        facility_type="blood_bank",
                        is_sample=False,
                        is_active=True,
                    )
                )
                existing_names.add(str(name).lower())
                created_facilities += 1
            db.flush()

        rows = ingest_dataframe(db, aggregate_demand(df), source="eraktkosh_scrape")
        if retrain and rows > 0:
            train_and_store(db, horizon=horizon)
        db.commit()
    return rows, created_facilities


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect blood stock snapshots from e-RaktKosh for BloodNet.")
    parser.add_argument("--url", default=SOURCE_URL, help="Public e-RaktKosh stock availability URL.")
    parser.add_argument("--from-html", type=Path, help="Parse a locally saved HTML file instead of fetching live.")
    parser.add_argument("--date", default=date.today().isoformat(), help="Snapshot date (YYYY-MM-DD).")
    parser.add_argument("--default-component", default="prbc", help="Fallback component (prbc, whole_blood, platelets, plasma).")
    parser.add_argument("--datasets-dir", type=Path, default=DEFAULT_DATASETS_DIR, help="Directory for CSV outputs.")
    parser.add_argument("--export-demand", action="store_true", help="Derive daily outflow CSV from accumulated snapshots.")
    parser.add_argument("--ingest", action="store_true", help="Ingest derived demand CSV into the BloodNet database.")
    parser.add_argument("--register-facilities", action="store_true", help="Register unseen blood banks when ingesting.")
    parser.add_argument("--train", action="store_true", help="Retrain forecasting models after ingesting.")
    parser.add_argument("--horizon", type=int, default=14, help="Forecast horizon in days when --train is set.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    snapshot_date = date.fromisoformat(args.date)

    if args.from_html:
        if not args.from_html.exists():
            print(f"Error: HTML file not found: {args.from_html}", file=sys.stderr)
            return 1
        html = args.from_html.read_text(encoding="utf-8", errors="ignore")
    else:
        try:
            html = fetch_stock_html(args.url)
        except Exception as exc:
            print(f"Failed to fetch e-RaktKosh page: {exc}", file=sys.stderr)
            return 1

    rows = parse_stock_html(html, snapshot_date=snapshot_date, default_component=args.default_component)
    if not rows:
        print(
            "No blood stock rows were found in the HTML. The page may load data dynamically via "
            "JavaScript after selecting a state/district; save the rendered results page and retry "
            "with --from-html.",
            file=sys.stderr,
        )
        return 2

    datasets_dir: Path = args.datasets_dir
    snapshot_path = datasets_dir / f"eraktkosh_stock_{snapshot_date.isoformat()}.csv"
    history_path = datasets_dir / "eraktkosh_stock_history.csv"
    fieldnames = ["date", "blood_bank_name", "city", "blood_group", "component", "available_units", "source"]
    written = write_csv(snapshot_path, fieldnames, rows)
    history_rows = merge_history(history_path, rows)
    print(f"Saved {written} row(s) to {snapshot_path}")
    print(f"Cumulative history now has {len(history_rows)} row(s) at {history_path}")

    if args.export_demand or args.ingest:
        demand_rows = derive_daily_demand(history_rows)
        demand_path = datasets_dir / "eraktkosh_derived_demand.csv"
        demand_fields = ["date", "hospital_id", "blood_bank_name", "blood_group", "component", "issued_units"]
        count = write_csv(demand_path, demand_fields, demand_rows)
        print(f"Exported {count} derived daily demand row(s) to {demand_path}")
        if count == 0:
            print("Note: at least 2 distinct snapshot dates are needed to derive daily demand.", file=sys.stderr)

        if args.ingest and count > 0:
            ingested, created = ingest_demand_into_db(
                demand_path,
                register_facilities=args.register_facilities,
                retrain=args.train,
                horizon=args.horizon,
            )
            print(f"Ingested {ingested} row(s) into DB (registered {created} new blood bank(s)).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
