from __future__ import annotations

from dataclasses import dataclass

import pulp

from app.core.constants import OPTIMIZATION_WEIGHTS, compatible_recipient_groups
from app.services.geo import haversine_km


@dataclass
class NodeStock:
    hospital_id: int
    hospital_name: str
    latitude: float | None
    longitude: float | None
    min_reserve: int
    priority: int
    blood_group: str
    component: str
    usable: int
    forecast: float
    safety: float
    incoming: int
    expiring_soon: int


@dataclass
class TransferRec:
    source_hospital_id: int
    source_name: str
    destination_hospital_id: int
    destination_name: str
    blood_group: str
    component: str
    recommended_units: int
    reason: str
    distance_km: float


def _safe_group(blood_group: str) -> str:
    return blood_group.replace("+", "pos").replace("-", "neg")


def _shortage(node: NodeStock) -> float:
    projected = node.usable + node.incoming
    return max(0.0, node.forecast + node.safety - projected)


def _surplus(node: NodeStock) -> float:
    projected = node.usable + node.incoming
    return max(0.0, projected - node.forecast - node.safety - node.min_reserve)


def solve_allocation(nodes: list[NodeStock], weights: dict | None = None) -> tuple[list[TransferRec], float, dict]:
    weights = weights or OPTIMIZATION_WEIGHTS
    by_key: dict[tuple[int, str, str], NodeStock] = {
        (n.hospital_id, n.blood_group, n.component): n for n in nodes
    }
    hospitals = {(n.hospital_id, n.hospital_name, n.latitude, n.longitude) for n in nodes}

    shortages: list[NodeStock] = [n for n in nodes if _shortage(n) >= 1]
    surpluses: list[NodeStock] = [n for n in nodes if _surplus(n) >= 1]

    prob = pulp.LpProblem("bloodnet_allocation", pulp.LpMinimize)
    x = {}
    unmet = {}
    leftover_expiring = {}

    pairs = []
    for src in surpluses:
        for dst in shortages:
            if src.hospital_id == dst.hospital_id:
                continue
            if src.component != dst.component:
                continue
            recipients = compatible_recipient_groups(src.blood_group, src.component)
            if dst.blood_group not in recipients:
                continue
            pairs.append((src, dst))

    for src, dst in pairs:
        key = (src.hospital_id, dst.hospital_id, src.blood_group, dst.blood_group, src.component)
        x[key] = pulp.LpVariable(
            f"x_{src.hospital_id}_{dst.hospital_id}_{_safe_group(src.blood_group)}_{_safe_group(dst.blood_group)}_{src.component}",
            lowBound=0,
            cat="Integer",
        )

    for dst in shortages:
        dkey = (dst.hospital_id, dst.blood_group, dst.component)
        unmet[dkey] = pulp.LpVariable(
            f"unmet_{dst.hospital_id}_{_safe_group(dst.blood_group)}_{dst.component}",
            lowBound=0,
        )
        incoming = pulp.lpSum(
            var
            for key, var in x.items()
            if key[1] == dst.hospital_id and key[3] == dst.blood_group and key[4] == dst.component
        )
        prob += unmet[dkey] >= _shortage(dst) - incoming

    for src in surpluses:
        outgoing = pulp.lpSum(
            var
            for key, var in x.items()
            if key[0] == src.hospital_id and key[2] == src.blood_group and key[4] == src.component
        )
        prob += outgoing <= _surplus(src)
        leftover_expiring[(src.hospital_id, src.blood_group, src.component)] = src.expiring_soon

    transport = []
    transfer_units = []
    for src, dst in pairs:
        key = (src.hospital_id, dst.hospital_id, src.blood_group, dst.blood_group, src.component)
        dist = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
        transport.append(weights["transport"] * dist * x[key])
        transfer_units.append(weights["transfer_penalty"] * x[key])

    unmet_term = pulp.lpSum(weights["unmet_demand"] * n.priority * unmet[k] for n, k in ((n, (n.hospital_id, n.blood_group, n.component)) for n in shortages))
    # Remaining expiring surplus is penalised after transfers of that product (clamped >= 0).
    waste_terms = []
    for src in surpluses:
        outgoing = pulp.lpSum(
            var
            for key, var in x.items()
            if key[0] == src.hospital_id and key[2] == src.blood_group and key[4] == src.component
        )
        exp_var = pulp.LpVariable(
            f"exp_left_{src.hospital_id}_{_safe_group(src.blood_group)}_{src.component}",
            lowBound=0,
        )
        prob += exp_var >= src.expiring_soon - outgoing
        waste_terms.append(weights["wastage"] * exp_var)

    prob += unmet_term + pulp.lpSum(transport) + pulp.lpSum(transfer_units) + pulp.lpSum(waste_terms)

    status = prob.solve(pulp.PULP_CBC_CMD(msg=False))
    objective = float(pulp.value(prob.objective) or 0)
    recs: list[TransferRec] = []
    if pulp.LpStatus[status] not in {"Optimal", "Feasible"}:
        recs = _greedy(pairs, weights)
        return recs, objective, weights

    for src, dst in pairs:
        key = (src.hospital_id, dst.hospital_id, src.blood_group, dst.blood_group, src.component)
        qty = int(round(pulp.value(x[key]) or 0))
        if qty <= 0:
            continue
        dist = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
        same_group = src.blood_group == dst.blood_group
        reason = (
            f"Moves {qty} {src.component} units from surplus at {src.hospital_name} "
            f"({int(_surplus(src))} transferable after reserve/forecast) to cover "
            f"{dst.hospital_name} shortage of {round(_shortage(dst), 1)} {dst.blood_group} units. "
            f"{'Exact group match' if same_group else f'Compatible {src.blood_group} → {dst.blood_group}'}. "
            f"Distance {dist:.1f} km. Source reserve of {src.min_reserve} units is preserved. "
            f"{src.expiring_soon} units at source are approaching expiry (FEFO preference)."
        )
        recs.append(
            TransferRec(
                source_hospital_id=src.hospital_id,
                source_name=src.hospital_name,
                destination_hospital_id=dst.hospital_id,
                destination_name=dst.hospital_name,
                blood_group=dst.blood_group,
                component=dst.component,
                recommended_units=qty,
                reason=reason,
                distance_km=round(dist, 2),
            )
        )
    recs.sort(key=lambda r: (-r.recommended_units, r.distance_km))
    return recs, objective, weights


def _greedy(pairs: list[tuple[NodeStock, NodeStock]], weights: dict) -> list[TransferRec]:
    remaining_surplus = {}
    remaining_shortage = {}
    recs = []
    ranked = []
    for src, dst in pairs:
        dist = haversine_km(src.latitude, src.longitude, dst.latitude, dst.longitude)
        score = _shortage(dst) * dst.priority - weights["transport"] * dist
        ranked.append((score, dist, src, dst))
    ranked.sort(reverse=True)
    for _, dist, src, dst in ranked:
        skey = (src.hospital_id, src.blood_group, src.component)
        dkey = (dst.hospital_id, dst.blood_group, dst.component)
        surplus = remaining_surplus.get(skey, _surplus(src))
        shortage = remaining_shortage.get(dkey, _shortage(dst))
        qty = int(min(surplus, shortage))
        if qty <= 0:
            continue
        remaining_surplus[skey] = surplus - qty
        remaining_shortage[dkey] = shortage - qty
        recs.append(
            TransferRec(
                source_hospital_id=src.hospital_id,
                source_name=src.hospital_name,
                destination_hospital_id=dst.hospital_id,
                destination_name=dst.hospital_name,
                blood_group=dst.blood_group,
                component=dst.component,
                recommended_units=qty,
                reason=f"Greedy fallback allocation of {qty} units over {dist:.1f} km after solver limit.",
                distance_km=round(dist, 2),
            )
        )
    return recs
