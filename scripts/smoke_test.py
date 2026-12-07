"""End-to-end smoke test against a RUNNING server (default http://localhost:8000).
Prints PASS/FAIL per item, exits 1 if any item fails. Run scripts/seed_demo.py --reset first.

  python scripts/smoke_test.py [--base http://localhost:8000]
"""
import argparse, io, json, sys, time

import httpx

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def png_bytes():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), (175, 178, 182)).save(buf, "PNG")
    return buf.getvalue()


def sse_events(resp):
    out = []
    for line in resp.iter_lines():
        if line.startswith("data: "):
            out.append((time.perf_counter(), json.loads(line[6:])))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base, timeout=60)

    # 1 landing + vendor
    r = c.get("/")
    html = r.text.lower()
    check("1. GET / trả landing", r.status_code == 200 and ("<canvas" in html or "hero" in html or "landing" in html),
          f"status {r.status_code}")
    import re
    srcs = html + c.get("/landing.js").text
    m = re.search(r"vendor/(three[^\"'\s)]*\.js)", srcs)
    if m:
        v = c.get(f"/vendor/{m.group(1)}")
        check("1b. three.js vendor 200", v.status_code == 200, f"/vendor/{m.group(1)} -> {v.status_code}")
    else:
        uses_cdn = "cdn.jsdelivr" in srcs or "unpkg" in srcs
        check("1b. three.js vendor hoặc CDN", uses_cdn, "dùng CDN (cần mạng cho 3D)" if uses_cdn else "không thấy vendor/CDN")

    # 2 login
    tok = {}
    for u, p in (("worker", "worker123"), ("lead", "lead123")):
        r = c.post("/api/login", json={"username": u, "password": p})
        tok[u] = r.json().get("token") if r.status_code == 200 else None
    check("2. Login worker + lead", all(tok.values()))
    check("2b. Sai mật khẩu -> 401", c.post("/api/login", json={"username": "lead", "password": "x"}).status_code == 401)
    W = {"Authorization": f"Bearer {tok['worker']}"}
    L = {"Authorization": f"Bearer {tok['lead']}"}

    # 3 worker forbidden on lead APIs
    codes = {p: c.request(m, p, headers=W, json=j).status_code for m, p, j in
             [("GET", "/api/settings", None), ("GET", "/api/review/queue", None), ("GET", "/api/alerts", None),
              ("POST", "/api/plan/replan", {"text": "x"})]}
    check("3. Worker -> 403 trên API của lead", all(v == 403 for v in codes.values()), str(codes))

    # 4 inspect
    r = c.post("/api/inspect", headers=W, data={"batch_id": "SMOKE-1", "station": "QC-01"},
               files={"files": ("smoke.png", png_bytes(), "image/png")})
    ok = r.status_code == 200
    item = r.json()[0] if ok else {}
    nodes = [t["node"] for t in item.get("agent_trace", [])]
    check("4. POST /api/inspect có decision, agent_trace, latency_ms",
          ok and item.get("auto_decision") in ("PASS", "FAIL", "NEEDS_REVIEW") and nodes[:4] == ["detect", "classify", "decide", "route"]
          and item.get("latency_ms") is not None, f"{item.get('auto_decision')} {nodes} {item.get('latency_ms')} ms")

    # 5 image auth
    iid = item.get("id")
    check("5. /api/images không token -> 401, có token -> 200",
          c.get(f"/api/images/{iid}").status_code == 401 and c.get(f"/api/images/{iid}", headers=W).status_code == 200)

    # 6 HITL review + audit
    q = c.get("/api/review/queue", headers=L).json()
    if not q:
        c.post("/api/inspect", headers=W, data={"batch_id": "SMOKE-1"}, files={"files": ("bad.jpg", b"not an image", "image/jpeg")})
        q = c.get("/api/review/queue", headers=L).json()
    if q:
        rid = q[0]["id"]
        rr = c.post(f"/api/review/{rid}", headers=L, json={"decision": "FAIL", "note": "smoke"}).json()
        aud = c.get("/api/audit?limit=5", headers={**L, "X-Admin-Unlock": "1"}).json()
        check("6. Lead duyệt HITL -> REVIEWED + audit_log",
              rr.get("status") == "REVIEWED" and any(x["action"] == "hitl_review" and x["target"] == str(rid) for x in aud))
    else:
        check("6. Lead duyệt HITL", False, "hàng chờ rỗng")

    # 7 analytics endpoints
    batch = "PB2412-06"
    shapes = {"/api/stats/batches": lambda j: "batches" in j, "/api/stats/trend": lambda j: isinstance(j, list),
              "/api/alerts": lambda j: "alerts" in j, "/api/maintenance": lambda j: "machines" in j,
              f"/api/trace/{batch}": lambda j: "materials" in j, "/api/analytics/spc": lambda j: "p_chart" in j}
    bad = []
    for p, f in shapes.items():
        rr = c.get(p, headers=L)
        if rr.status_code != 200 or not f(rr.json()):
            bad.append(f"{p}:{rr.status_code}")
    check("7. stats/trend/alerts/maintenance/trace/spc JSON đúng dạng", not bad, ", ".join(bad))

    # 8 chat stream
    t0 = time.perf_counter()
    with c.stream("POST", "/api/chat", headers=W, json={"message": "Tình hình lô PB2412-01?"}) as rr:
        ev = sse_events(rr)
    deltas = [t for t, e in ev if e["type"] == "delta"]
    done = [t for t, e in ev if e["type"] == "done"]
    check("8. /api/chat stream ≥3 delta, delta đầu đến trước done",
          len(deltas) >= 3 and done and deltas[0] < done[0] and ev[0][1]["type"] == "meta",
          f"{len(deltas)} delta, delta đầu {deltas[0]-t0:.2f}s, done {done[0]-t0:.2f}s" if deltas and done else "")

    # 9 replan + approve
    rr = c.post("/api/plan/replan", headers=L, json={"text": "Chuyền 2 bảo trì đến 14h, ưu tiên đơn ORD-05"})
    p = rr.json() if rr.status_code == 200 else {}
    ap_ = c.post(f"/api/plan/{p.get('id')}/approve", headers=L, json={"note": "smoke"}).json() if p else {}
    check("9. /api/plan/replan có trạng thái solver; approve -> APPROVED",
          p.get("solver_status") in ("OPTIMAL", "FEASIBLE", "INFEASIBLE") and ap_.get("status") == "APPROVED",
          f"{p.get('solver_status')} parsed_by={p.get('parsed_by')}")

    # 10 station signal never REJECT without lead review
    r1 = c.post("/api/inspect", headers=W, data={"batch_id": "SMOKE-2", "station": "QC-01"},
                files={"files": ("s2.png", png_bytes(), "image/png")}).json()[0]
    sig = c.get("/api/station/QC-01/signal", headers=W).json()
    rows = c.get("/api/inspections?limit=1000", headers=W).json()
    leaked = [x["id"] for x in rows if x.get("station_signal") == "REJECT" and not x.get("reviewer")]
    check("10. Tín hiệu trạm không REJECT khi chưa được lead duyệt", sig["signal"] != "REJECT" and not leaked,
          f"signal={sig['signal']} for #{sig['inspection_id']}")

    # 11 threshold validation
    rr = c.put("/api/settings/thresholds", headers={**L, "X-Admin-Unlock": "1"}, json={"CONF_MIN": 0.8, "CONF_HIGH": 0.5})
    check("11. CONF_MIN > CONF_HIGH -> 400/422", rr.status_code in (400, 422), str(rr.status_code))

    # 12 v3: big data endpoints (only meaningful when seed_big.py was run; otherwise checks the empty shape)
    t0 = time.perf_counter()
    ov = c.get("/api/stats/overview", headers=L).json()
    dt = time.perf_counter() - t0
    sim = c.get("/api/sim/status", headers=L).json()
    pg = c.get("/api/inspections/page?limit=20&count=1", headers=L).json()
    dim = c.get("/api/stats/dimension?by=batch&sort=rate&limit=5", headers=L).json()
    ts = c.get("/api/stats/timeseries", headers=L).json()
    check("12. v3 stats/page/dimension/timeseries/sim đúng dạng và < 2 s",
          ov["total"] == pg["total"] and len(pg["items"]) <= 20 and dim["rows"] is not None and ts["points"] is not None
          and "big_loaded" in sim and dt < 2.0, f"n={ov['total']} overview {dt * 1000:.0f} ms")
    g = c.get("/api/glossary", headers=W).json()["terms"]
    ag = c.get("/api/agents", headers=W).json()["agents"]
    check("13. glossary + agents", len(g) >= 25 and len(ag) == 6, f"{len(g)} terms, {len(ag)} agents")
    pid = p.get("id")
    op = c.get(f"/api/plan/{pid}/options", headers=L)
    check("14. plan options (đánh đổi) có đúng 1 phương án đề xuất; worker bị 403",
          op.status_code == 200 and sum(o["is_recommended"] for o in op.json()["options"]) == 1
          and c.get(f"/api/plan/{pid}/options", headers=W).status_code == 403)

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} PASS")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
