"""CP-SAT line (re)scheduling with maintenance windows and BOM stock limits.

Time unit = 15 min (UNIT). Each order goes to exactly one line (optional intervals, AddExactlyOne);
AddNoOverlap per line including fixed maintenance/downtime intervals; Σ material used by scheduled orders
≤ available stock (bom.py). Objective: min Σ priority_weight × tardiness (+ makespan as secondary,
+ huge penalty for deferred orders when allow_defer=True). If strict solve is INFEASIBLE, relaxed variants
pinpoint the binding constraint (e.g. material shortage).
"""
import math

from ortools.sat.python import cp_model

from . import bom as bom_mod

UNIT_H = 0.25
PRIORITY_WEIGHT = {1: 1, 2: 3, 3: 6}
BOOST_WEIGHT = 20
TIME_LIMIT_S = 10.0


def _u(h: float) -> int:
    return int(round(h / UNIT_H))


def solve(data: dict, constraints: dict | None = None, allow_defer: bool = False, use_material: bool = True,
          use_downtime: bool = True) -> dict:
    """data: {lines:[{line,capacity_per_h,maintenance:[{start_h,end_h}]}], orders:[{order,qty,due_h,priority}],
    bom:{type:per_cell}, inventory:[{lot_id,type,qty,reserved,quarantined}], horizon_h}"""
    c = constraints or {}
    lines, orders = data["lines"], data["orders"]
    prio = set(c.get("priority_orders", []))
    quarantine = set(c.get("quarantine_lots", []))
    horizon = _u(data.get("horizon_h", 72)) * 3
    m = cp_model.CpModel()
    assign, starts, ends, present = {}, {}, {}, {}
    per_line = {l["line"]: [] for l in lines}
    for o in orders:
        oid = o["order"]
        lits = []
        s = m.NewIntVar(0, horizon, f"s_{oid}")
        e = m.NewIntVar(0, horizon, f"e_{oid}")
        for l in lines:
            dur = max(1, math.ceil(o["qty"] / l["capacity_per_h"] / UNIT_H))
            b = m.NewBoolVar(f"x_{oid}_{l['line']}")
            iv = m.NewOptionalIntervalVar(s, dur, e, b, f"iv_{oid}_{l['line']}")
            per_line[l["line"]].append(iv)
            assign[(oid, l["line"])] = (b, dur)
            lits.append(b)
        p = m.NewBoolVar(f"p_{oid}")
        m.Add(sum(lits) == p)
        if not allow_defer:
            m.Add(p == 1)
        present[oid] = p
        starts[oid], ends[oid] = s, e
    for l in lines:
        windows = list(l.get("maintenance", []))
        if use_downtime:
            windows += [{"start_h": d["start_h"], "end_h": d["end_h"]} for d in c.get("line_downtime", []) if d["line"] == l["line"]]
        for k, w in enumerate(windows):
            a, b_ = _u(w["start_h"]), _u(w["end_h"])
            if b_ > a:
                per_line[l["line"]].append(m.NewIntervalVar(a, b_ - a, b_, f"mw_{l['line']}_{k}"))
        m.AddNoOverlap(per_line[l["line"]])
    if use_material:
        av = bom_mod.available(data["inventory"], quarantine)
        for t, per in data["bom"].items():
            scale = 1000
            m.Add(sum(int(round(per * o["qty"] * scale)) * present[o["order"]] for o in orders)
                  <= int(math.floor(av.get(t, 0.0) * scale)))
    tard, weights = {}, {}
    for o in orders:
        oid = o["order"]
        t = m.NewIntVar(0, horizon, f"t_{oid}")
        m.Add(t >= ends[oid] - _u(o["due_h"])).OnlyEnforceIf(present[oid])
        m.Add(t == 0).OnlyEnforceIf(present[oid].Not())
        tard[oid] = t
        weights[oid] = BOOST_WEIGHT if oid in prio else PRIORITY_WEIGHT.get(int(o["priority"]), 1)
    mk = m.NewIntVar(0, horizon, "makespan")
    for o in orders:
        m.Add(mk >= ends[o["order"]]).OnlyEnforceIf(present[o["order"]])
    obj = sum(weights[k] * tard[k] for k in tard) * 100 + mk
    if allow_defer:
        obj += sum((1 - present[o["order"]]) * 10 ** 7 * weights[o["order"]] for o in orders)
    m.Minimize(obj)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = TIME_LIMIT_S
    solver.parameters.num_workers = 4
    st = solver.Solve(m)
    status = {cp_model.OPTIMAL: "OPTIMAL", cp_model.FEASIBLE: "FEASIBLE", cp_model.INFEASIBLE: "INFEASIBLE"}.get(st, "UNKNOWN")
    res = {"solver_status": status, "assignments": [], "deferred": []}
    if status not in ("OPTIMAL", "FEASIBLE"):
        return res
    used_orders = []
    for o in orders:
        oid = o["order"]
        if not solver.Value(present[oid]):
            res["deferred"].append(oid)
            continue
        used_orders.append(o)
        line = next(l["line"] for l in lines if solver.Value(assign[(oid, l["line"])][0]))
        s_h, e_h = solver.Value(starts[oid]) * UNIT_H, solver.Value(ends[oid]) * UNIT_H
        res["assignments"].append({"order": oid, "line": line, "qty": o["qty"], "start_h": s_h, "end_h": e_h,
                                   "due_h": o["due_h"], "late_h": max(0.0, e_h - o["due_h"]),
                                   "priority": o["priority"], "boosted": oid in prio})
    res["assignments"].sort(key=lambda a: (a["line"], a["start_h"]))
    res["kpi"] = kpi(res["assignments"], weights, data)
    res["bom_check"] = bom_mod.check(used_orders, data["bom"], data["inventory"], quarantine)
    res["objective"] = solver.ObjectiveValue()
    return res


def kpi(assignments, weights, data) -> dict:
    hz = data.get("horizon_h", 72)
    # KPI uses base priority weights (not the temporary boost) so before/after are comparable
    base = {o["order"]: PRIORITY_WEIGHT.get(int(o["priority"]), 1) for o in data["orders"]}
    return {"weighted_tardiness": round(sum(base.get(a["order"], 1) * a["late_h"] for a in assignments), 2),
            "total_tardiness_h": round(sum(a["late_h"] for a in assignments), 2),
            "makespan_h": max((a["end_h"] for a in assignments), default=0),
            "late_orders": [a["order"] for a in assignments if a["late_h"] > 0],
            "output_in_horizon": sum(a["qty"] for a in assignments if a["end_h"] <= hz)}


def diagnose(data, constraints) -> list[str]:
    """Strict model infeasible: re-solve relaxed variants to name the binding constraint."""
    reasons = []
    q = set((constraints or {}).get("quarantine_lots", []))
    chk = bom_mod.check(data["orders"], data["bom"], data["inventory"], q)
    for r in chk["rows"]:
        if r["shortage"] > 0:
            reasons.append(f"Thiếu vật tư {r['type']}: cần {r['need']:g}, khả dụng {r['available']:g}, thiếu {r['shortage']:g}")
    if not reasons:
        if solve(data, constraints, use_downtime=False)["solver_status"] in ("OPTIMAL", "FEASIBLE"):
            reasons.append("Khung dừng chuyền/bảo trì mới làm không đủ thời gian sản xuất trong chân trời lập lịch")
        else:
            reasons.append("Tổng công suất các chuyền không đủ cho các đơn trong chân trời lập lịch")
    return reasons
