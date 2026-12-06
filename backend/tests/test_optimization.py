from app.core.constants import OPTIMIZATION_WEIGHTS
from app.optimization.engine import NodeStock, solve_allocation
from app.services.alerts import classify


def _node(**kwargs):
    defaults = dict(
        hospital_id=1,
        hospital_name="A",
        latitude=18.52,
        longitude=73.85,
        min_reserve=4,
        priority=1,
        blood_group="O+",
        component="prbc",
        usable=10,
        forecast=5,
        safety=1,
        incoming=0,
        expiring_soon=0,
    )
    defaults.update(kwargs)
    return NodeStock(**defaults)


def test_solver_moves_surplus_to_shortage_and_keeps_reserve():
    source = _node(hospital_id=1, hospital_name="Source", usable=40, forecast=4, safety=2, min_reserve=8, expiring_soon=6)
    dest = _node(
        hospital_id=2,
        hospital_name="Dest",
        latitude=18.54,
        longitude=73.90,
        usable=2,
        forecast=20,
        safety=4,
        min_reserve=6,
        priority=4,
    )
    recs, objective, weights = solve_allocation([source, dest], OPTIMIZATION_WEIGHTS)
    assert weights["unmet_demand"] == 100.0
    assert recs
    rec = recs[0]
    assert rec.source_hospital_id == 1
    assert rec.destination_hospital_id == 2
    assert rec.recommended_units > 0
    transferable = 40 + 0 - 4 - 2 - 8
    assert rec.recommended_units <= transferable


def test_incompatible_components_are_not_mixed():
    source = _node(component="plasma", usable=30, forecast=1, safety=0, min_reserve=0)
    dest = _node(hospital_id=2, hospital_name="Dest", component="prbc", usable=0, forecast=12, safety=2)
    recs, _, _ = solve_allocation([source, dest])
    assert recs == []


def test_shortage_formula_and_classes():
    from app.services.alerts import classify as cls

    forecast, safety, projected = 10, 2, 5
    shortage = max(0, forecast + safety - projected)
    assert shortage == 7
    assert cls(7, 0, 5, 0, 10) in {"critical_shortage", "low_stock"}
    assert cls(0, 20, 30, 0, 8) == "surplus"
