import json

from sqlalchemy.orm import Session

from app.core.constants import OPTIMIZATION_WEIGHTS
from app.models import Hospital, OptimizationResult, OptimizationRun, ShortageAlert
from app.optimization.engine import NodeStock, solve_allocation
from app.services.alerts import refresh_alerts
from app.services.inventory import current_usable_map, expire_overdue_batches, is_expiring_soon, usable_units
from app.models import InventoryBatch


def build_nodes(db: Session, period: int = 7) -> list[NodeStock]:
    expire_overdue_batches(db)
    alerts = refresh_alerts(db, period)
    hospitals = {h.id: h for h in db.query(Hospital).all()}
    expiring = {}
    for batch in db.query(InventoryBatch).all():
        if is_expiring_soon(batch):
            key = (batch.hospital_id, batch.blood_group, batch.component)
            expiring[key] = expiring.get(key, 0) + usable_units(batch)
    nodes = []
    for alert in alerts:
        hospital = hospitals[alert.hospital_id]
        nodes.append(
            NodeStock(
                hospital_id=hospital.id,
                hospital_name=hospital.name,
                latitude=hospital.latitude,
                longitude=hospital.longitude,
                min_reserve=hospital.min_reserve_units,
                priority=hospital.priority,
                blood_group=alert.blood_group,
                component=alert.component,
                usable=alert.usable_units,
                forecast=alert.forecasted_demand,
                safety=alert.safety_stock,
                incoming=alert.expected_incoming,
                expiring_soon=expiring.get((alert.hospital_id, alert.blood_group, alert.component), 0),
            )
        )
    return nodes


def run_optimization(db: Session, user_id: int | None, period: int = 7) -> OptimizationRun:
    nodes = build_nodes(db, period)
    recs, objective, weights = solve_allocation(nodes, OPTIMIZATION_WEIGHTS)
    run = OptimizationRun(
        created_by=user_id,
        objective_value=round(objective, 3),
        weights_json=json.dumps(weights),
        notes="Weighted MILP: unmet demand, wastage, transport, transfer penalty. Sample network data.",
    )
    db.add(run)
    db.flush()
    for rec in recs:
        db.add(
            OptimizationResult(
                run_id=run.id,
                source_hospital_id=rec.source_hospital_id,
                destination_hospital_id=rec.destination_hospital_id,
                blood_group=rec.blood_group,
                component=rec.component,
                recommended_units=rec.recommended_units,
                reason=rec.reason,
                distance_km=rec.distance_km,
                status="pending",
            )
        )
    db.flush()
    db.refresh(run)
    return run
