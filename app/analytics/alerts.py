"""Aggregate every alert (SPC, Western Electric, shift cluster, location cluster, vibration, incident)."""
from collections import defaultdict

from .. import db
from . import spc, vibration

CELL_VI = ["trên-trái", "trên-giữa", "trên-phải", "giữa-trái", "chính giữa", "giữa-phải", "dưới-trái", "dưới-giữa", "dưới-phải"]


def compute(rows=None) -> list[dict]:
    at = db.now_iso()
    alerts = []
    s = spc.summary(rows)  # rows=None -> SQL aggregates
    for p in s["p_chart"]["points"]:
        if p["p"] > p["ucl"]:
            alerts.append({"id": f"spc:batch:{p['batch_id']}", "kind": "spc_batch", "target": p["batch_id"],
                           "value": p["p"], "limit": p["ucl"], "rule": "p-chart: 1 điểm ngoài 3σ",
                           "message": f"Lô {p['batch_id']}: tỉ lệ lỗi {p['p']:.1%} > UCL {p['ucl']:.1%}",
                           "at": at, "severity": "critical"})
    for v in s["p_chart"]["violations"] + s["u_chart"]["violations"]:
        if v["rule"].startswith("WE1"):
            continue  # already reported above / below
        alerts.append({"id": f"we:{v['rule'][:3]}:{v['label']}", "kind": "western_electric", "target": str(v["label"]),
                       "value": None, "limit": None, "rule": v["rule"], "message": f"{v['rule']} tại {v['label']}",
                       "at": at, "severity": "warning"})
    for p in s["u_chart"]["points"]:
        if p["u"] > p["ucl"]:
            alerts.append({"id": f"u:{p['label']}", "kind": "spc_shift", "target": p["label"], "value": p["u"],
                           "limit": p["ucl"], "rule": "u-chart: 1 điểm ngoài 3σ",
                           "message": f"{p['label']}: {p['u']:.2f} lỗi/sp > UCL {p['ucl']:.2f}", "at": at,
                           "severity": "warning"})
    for b in s["shift_cluster"]:
        if b["alert"]:
            alerts.append({"id": f"shift:{b['label']}", "kind": "shift_cluster", "target": b["label"],
                           "value": b["density"], "limit": b["limit"], "rule": "Mật độ lỗi > TB + 2σ các ca trước",
                           "message": f"Cụm lỗi ca {b['label']}: {b['density']:.2f} lỗi/sp", "at": at, "severity": "warning"})
    for c in s["location"]["cells"]:
        if c["flag"]:
            alerts.append({"id": f"loc:{c['cell']}", "kind": "location_cluster", "target": f"ô {c['cell']} ({CELL_VI[c['cell']]})",
                           "value": c["count"], "limit": None, "rule": f"Binomial p={c['p_value']} < 0.01, ≥5 lỗi",
                           "message": f"Lỗi lặp lại cùng vị trí {CELL_VI[c['cell']]} ({c['count']} lỗi, nghi khuôn/đồ gá)",
                           "at": at, "severity": "warning"})
    machines = vibration.machines_status(with_spectrum=False)
    for m in machines:
        if m["status"] != "OK":
            alerts.append({"id": f"vib:{m['machine']}", "kind": "vibration", "target": m["machine"],
                           "value": m["rms_latest"], "limit": m["ucl_rms"], "rule": "; ".join(m["reasons"]),
                           "message": f"Máy {m['machine']} ({m['station']}) cần bảo trì: " + "; ".join(m["reasons"]),
                           "at": at, "severity": "critical" if m["status"] == "MAINTENANCE" else "warning",
                           "station": m["station"]})
    # incident = machine vibration alarm + its station's defect rate above overall mean at the same time
    by_st = defaultdict(list)
    for r in (rows[-300:] if rows is not None else spc.query_rows(limit=300)):
        by_st[r["station"]].append(spc.is_defective(r))
    overall = sum(sum(v) for v in by_st.values()) / max(1, sum(len(v) for v in by_st.values()))
    for m in machines:
        st = by_st.get(m["station"])
        if m["status"] != "OK" and st and sum(st) / len(st) > overall:
            alerts.append({"id": f"incident:{m['machine']}", "kind": "incident", "target": m["station"],
                           "value": round(sum(st) / len(st), 4), "limit": round(overall, 4),
                           "rule": "Cảnh báo rung + tỉ lệ lỗi trạm cao hơn trung bình",
                           "message": f"Sự cố gộp: máy {m['machine']} rung bất thường và trạm {m['station']} có tỉ lệ lỗi "
                                      f"{sum(st) / len(st):.1%} > TB {overall:.1%}", "at": at, "severity": "critical",
                           "machine": m["machine"]})
    return alerts
