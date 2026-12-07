# Visual QC Agent – API contract (backend ↔ frontend)

Base URL: `http://localhost:8000`. All JSON. `/` serves `static/index.html` (landing). Static files are served from `static/` at the root (`/app.js`, `/vendor/three.module.js`, ...).

**Auth:** `Authorization: Bearer <token>` on every `/api/*` call except `/api/login` and `/api/health`.
Where a header cannot be sent (`<img src>`, `EventSource`), add `?token=<token>` to the URL instead (accepted everywhere).
Errors: `{"detail": "thông báo tiếng Việt"}` with 400 (bad input), 401 (no/expired token), 403 (worker calling a lead API), 404, 413, 422 (schema).

Roles: `worker` (Công nhân trạm QC), `lead` (Trưởng QC). "any" = both roles. Lead-only APIs return **403 for worker at the backend**.

---

## 1. SSE format (used by chat, AI explanations, plan explanations)

Response `Content-Type: text/event-stream`. Each event is one line `data: <json>` followed by a blank line:

```
data: {"type":"meta","sources":["stats:PB2412-01","sop:3.2"],"llm":false}

data: {"type":"delta","text":"Lô L"}

data: {"type":"delta","text":"OT-A có"}

data: {"type":"done"}
```

- `meta` (first, exactly once): `sources` = list of strings (what data was used), `llm` = true if Trợ lý AI CellGuard answers, false if rule-based fallback (text then ends with "(trả lời theo luật, chưa bật Trợ lý AI CellGuard)").
- `delta` (≥ 1): append `text` to the bubble. Fallback streams 2–4 chars every 15–25 ms; Trợ lý AI CellGuard sends bigger chunks → frontend should queue characters.
- `error` (optional): `{"type":"error","message":"..."}` then `done`.
- `done` (last).

POST streams must be read with `fetch` + `response.body.getReader()` (EventSource cannot POST).

## 2. Live station stream (SSE, GET)

`GET /api/stream/inspections?token=<token>` (any) — use `EventSource`. Same `data: <json>` lines; a `{"type":"ping"}` every 15 s.

| type | payload |
|---|---|
| `inspection` | `{"type":"inspection","item": <Inspection>}` (new result from upload or station inbox) |
| `review` | `{"type":"review","item": <Inspection>}` (lead approved a HITL item) |
| `alert` | `{"type":"alert","item": <Alert>}` (new alert from Analytics agent) |
| `plan` | `{"type":"plan","item": <PlanSummary>}` (new PROPOSED plan from supervisor or replan) |
| `agent_run` | `{"type":"agent_run","item": <AgentRun>}` (supervisor chain finished) |
| `ping` | keep-alive |

---

## 3. Objects

**Inspection**
```json
{
 "id": 12, "batch_id": "PB2412-01", "station": "QC-01", "orig_name": "a.jpg",
 "width": 1280, "height": 960, "created_at": "2026-12-07T10:31:02+07:00", "shift": "Ca 1 (06-14)",
 "created_by": "worker", "detector": "YOLO (best.pt)",
 "detections": [{"cls":"pouch_dent","label_vi":"Móp","conf":0.82,"box":[x1,y1,x2,y2],
                 "polygon":[[x,y],...] | null,"area_ratio":0.012,"severity":"major","severity_level":2,
                 "ambiguous":false,"location":"trên-trái","grid_cell":0}],
 "auto_decision": "PASS|FAIL|NEEDS_REVIEW", "decision_reason": "...",
 "status": "PASS|FAIL|PENDING_REVIEW|REVIEWED", "final_decision": "PASS|FAIL|null",
 "reviewer": null, "review_note": null, "reviewed_at": null,
 "explanation": "giải thích theo luật (luôn có)",
 "explanation_llm": "giải thích Trợ lý AI CellGuard (null tới khi chạy xong)", "explanation_llm_source": "gemini:<model>|template|null",
 "latency_ms": 64.2, "fail_safe": false,
 "agent_trace": [{"node":"detect","ms":60.1,"summary":"2 phát hiện"},{"node":"classify",...},{"node":"decide",...},{"node":"route",...},{"node":"hitl|finalize",...}],
 "station_signal": "HOLD|RELEASE|REJECT", "is_demo": 0
}
```
Box/polygon are in pixels of the original image (`width`×`height`). `grid_cell` 0..8 = 3×3 grid row-major. `box` in the image coordinates. Image itself: `GET /api/images/{id}`.

**Alert** `{"id":"spc:batch:PB2412-03","kind":"spc_batch|western_electric|shift_cluster|location_cluster|vibration|incident","target":"PB2412-03","value":0.42,"limit":0.21,"rule":"1 điểm ngoài 3σ","message":"...","at":"...","severity":"warning|critical"}`

**PlanSummary** `{"id":3,"status":"PROPOSED|APPROVED|REJECTED","created_at":"...","created_by":"lead|supervisor","trigger":"...","solver_status":"OPTIMAL|FEASIBLE|INFEASIBLE","kpi":{"weighted_tardiness":..,"total_tardiness_h":..,"makespan_h":..,"late_orders":[..]}}`

**AgentRun** `{"id":5,"started_at":"...","trigger":"alert:...","status":"done|error","steps":[{"agent":"inspection|analytics|trace_rca|planning|hitl","ms":12.3,"input":"...","output":"..."}],"plan_id":3|null}`

---

## 4. Endpoints

### Auth & config
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| POST | `/api/login` | – | `{"username","password"}` | `{"token","role","name","username"}`; 401 wrong password |
| GET | `/api/me` | any | – | `{"username","role","name"}` |
| GET | `/api/health` | – | – | `{"ok":true,"detector","is_stub"}` |
| GET | `/api/config` | any | – | `{"detector","is_stub","task","model_classes":[..],"conf_min","conf_high","area_upgrade","classes":{cls:label_vi},"base_severity":{cls:"minor|major|critical"},"gemini":bool,"gemini_model","llm_send_image":bool,"stations":["QC-01","QC-02","QC-03"]}` |

### Inspection (Bước 4)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| POST | `/api/inspect` | any | multipart: `files` (1..n images), `batch_id`, `station` (default QC-01) | `[Inspection, ...]`. Rule explanation included; Trợ lý AI CellGuard explanation is filled later in background (poll `GET /api/inspections/{id}` or stream `/explain`). Errors per image never 500: broken image/timeout → `NEEDS_REVIEW`, `fail_safe:true` |
| GET | `/api/inspections` | any | query `batch_id`, `status`, `station`, `limit` (≤1000, default 100) | `[Inspection]` newest first |
| GET | `/api/inspections/{id}` | any | – | `Inspection` |
| GET | `/api/images/{id}` | any | (header or `?token=`) | JPEG; `Cache-Control: private, no-store` |
| POST | `/api/inspections/{id}/explain` | any | – | **SSE** (§1) – AI explanation typed out; also saved to `explanation_llm` |
| POST | `/api/inspections/{id}/analyze` | any | – | `{"source","text"}` (5-Whys/Ishikawa text for one image, legacy) |
| GET | `/api/stream/inspections` | any | `?token=` | **SSE** (§2) |
| GET | `/api/station/{station}/signal` | any | – | `{"station","inspection_id","signal":"HOLD|RELEASE|REJECT","reason","at"}`; `REJECT` only after lead reviewed FAIL |
| PUT | `/api/station/{station}/batch` | any | `{"batch_id"}` | `{"station","batch_id"}` (open batch used for inbox images without subfolder) |
| GET | `/api/stations` | any | – | `[{"station","open_batch","inbox":"data/station_inbox/QC-01","last_signal"}]` |

### HITL (Bước 4)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/review/queue` | lead | – | `[Inspection]` with `status=PENDING_REVIEW`, oldest first |
| POST | `/api/review/{id}` | lead | `{"decision":"PASS|FAIL","note":""}` | `Inspection` (status `REVIEWED`); writes `audit_log` |

### Stats & analytics (Bước 7)
| Method | Path | Role | Response |
|---|---|---|---|
| GET | `/api/stats/batches` | any | `{"pbar","batches":[{"batch_id","total","auto":{..},"final":{..},"pending","defects":{cls:n},"severity":{..},"defect_rate","fail_rate","review_rate","n_decided","ucl","lcl","alert","first_at","last_at"}]}`. **`defect_rate`** = the one rate used everywhere (p-chart, trace, chat, alerts): items with final FAIL, or not yet reviewed and auto decision ≠ PASS, divided by all items. `fail_rate` = FAIL / decided items only (label it "tỉ lệ FAIL đã chốt"). `ucl`/`lcl` apply to `defect_rate` |
| GET | `/api/stats/batch/{batch_id}` | any | one batch summary |
| GET | `/api/stats/trend` | any | `[{"day","shift","total","defects":{..},"n_defects","fail_rate","alert"}]` |
| GET | `/api/analytics/spc` | any | `{"p_chart":{"pbar","points":[{"batch_id","n","p","ucl","lcl","out"}],"violations":[{"rule","index","batch_id"}]},"u_chart":{"ubar","points":[{"label","n","u","ucl","lcl","out"}],"violations":[..]},"location":{"cells":[{"cell":0..8,"count","p_value","flag"}],"n_items","n_defects"},"shift_cluster":[..]}` |
| GET | `/api/alerts` | lead | `{"alerts":[Alert],"counts":{"total","critical"}}` |
| GET | `/api/maintenance` | lead | `{"machines":[{"machine","station","status":"OK|WARNING|MAINTENANCE","rms_latest","ucl_rms","band_energy_latest","ucl_band","fault_freq_hz","peak_freq_hz","kurtosis_latest","reasons":[..],"rms_trend":[{"t","rms","band"}],"spectrum":{"freq":[..],"amp":[..]}}]}` (spectrum ≤ 500 Hz, downsampled) |

### Trace & RCA (Bước 8)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/trace/{batch_id}` | lead | – | `{"batch_id","fail_rate","n","materials":[{"lot_id","type","supplier","received","quarantined","batches":[{"batch_id","n","fail_rate"}],"with":{"n","fail"},"without":{"n","fail"},"p_value","rank"}],"machines":[..],"stations":[..],"shifts":[..],"suspect":{"lot_id","p_value"}|null}` (materials sorted by p_value) |
| POST | `/api/rca/{batch_id}` | lead | – | `{"batch_id","source":"gemini:<model>|template","ishikawa":{"Man":{"hypothesis","evidence"},"Machine":..,"Method":..,"Material":..,"Measurement":..,"Environment":..},"five_whys":["..",x5],"actions":[".."],"citations":["SOP 3.2","FMEA pouch_dent"],"confidence":"thấp|trung bình|cao","note":"Giả thuyết, cần QC xác nhận","evidence":{...}}` |
| GET | `/api/docs/sop` | any | – | `{"sections":[{"id":"3.2","title","text"}]}` |
| GET | `/api/docs/fmea` | any | – | `{"rows":[{"item","failure_mode","effect","cause","S","O","D","RPN","action"}]}` sorted by RPN desc |

### Planning (Bước 9)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/plan/data` | lead | – | `{"lines":[{"line","capacity_per_h","maintenance":[{"start_h","end_h"}]}],"orders":[{"order","qty","due_h","priority"}],"bom":{"material_type":qty_per_cell},"inventory":[{"lot_id","type","qty","reserved","quarantined"}],"bom_check":{"rows":[{"type","need","available","shortage"}],"ok"}}` (hours are relative to plan start, horizon 0..72) |
| GET | `/api/plan` | lead | – | `[PlanSummary]` newest first |
| GET | `/api/plan/{id}` | lead | – | `PlanSummary` + `{"constraints":{..},"assignments":[{"order","line","start_h","end_h","due_h","late_h","priority"}],"bom_check":{..},"compare":{"before":{kpi},"after":{kpi},"changed_orders":[..]},"explanation","explanation_source","infeasible_reasons":[..],"deferred":[order ids],"fallback_status":"OPTIMAL|FEASIBLE|null"}`. When `solver_status` is INFEASIBLE, `assignments` is the fallback schedule with `deferred` orders left out |
| POST | `/api/plan/replan` | lead | `{"text":"Chuyền 2 bảo trì đến 14h, ưu tiên ORD-05"}` and/or `{"constraints":{"line_downtime":[{"line":"L2","start_h":0,"end_h":4}],"priority_orders":["ORD-05"],"quarantine_lots":["AL-2412-03"]}}` | full plan object (status `PROPOSED`) + `"parsed_by":"gemini|rules|manual"`, `"validation_errors":[..]` |
| POST | `/api/plan/{id}/approve` | lead | `{"note":""}` | plan with `APPROVED` (audit_log) |
| POST | `/api/plan/{id}/reject` | lead | `{"note":""}` | plan with `REJECTED` |
| POST | `/api/plan/{id}/explain` | lead | – | **SSE** (§1) explanation of trade-offs |

### Multi-agent supervisor (Bước 11)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/agent/runs` | lead | `?limit=20` | `[AgentRun]` newest first |
| GET | `/api/agent/runs/{id}` | lead | – | `AgentRun` |
| POST | `/api/agent/supervisor/run` | lead | `{"batch_id": "PB2412-03"}` (optional) | `AgentRun` (runs synchronously, manual trigger) |

### Chat (Bước 6)
| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| POST | `/api/chat` | any | `{"message":"Tình hình lô PB2412-01?","history":[{"role":"user|assistant","text":"..."}]}` (history ≤ 10) | **SSE** (§1) |

### Settings (Bước 3, lead only)
| Method | Path | Request | Response |
|---|---|---|---|
| GET `/api/settings` | – | `{...config, "model":{"file","task","classes","loaded_at","is_stub","class_warning"},"thresholds":{"CONF_MIN","CONF_HIGH","AREA_UPGRADE","BASE_SEVERITY":{cls:"minor|major|critical"}},"gemini_key_set":bool,"gemini_model","llm_send_image","eval": <reports/eval.json or null>,"docs":["sop_pouch_qc.md",..]}` |
| PUT `/api/settings/thresholds` | `{"CONF_MIN":0.25,"CONF_HIGH":0.6,"AREA_UPGRADE":0.03,"BASE_SEVERITY":{"pouch_dent":"major"}}` (all optional) | same as GET; 400 if not `0<CONF_MIN<CONF_HIGH<1` |
| POST `/api/settings` | `{"GEMINI_MODEL","GEMINI_API_KEY","LLM_PROVIDER":"gemini|openai_compat","LLM_BASE_URL","LLM_MODEL","LLM_API_KEY","LLM_SEND_IMAGE":bool, +threshold fields}` (key write-only) | same as GET |
| POST `/api/settings/model` | multipart `file` (.pt ≤ 200 MB) – use XHR for upload progress | same as GET; 400 if it cannot load (old model kept) |
| POST `/api/settings/docs` | multipart `file` (.md/.txt/.csv ≤ 1 MB) | `{"saved":"docs/<name>","docs":[..]}` |
| GET `/api/audit` | `?limit=100` | `[{"id","at","user","action","target","old","new"}]` |

---

## 5. v3 additions (big simulated data, fast stats, agents, glossary)

All new endpoints: auth as above. Big data is **simulated** (`sim_set="big"`, detector label "MÔ PHỎNG-BIG", `is_demo=1`); the UI must show a "mô phỏng" badge when `sim_set` is set. Filters shared by the stats endpoints (all optional query params): `station`, `shift` (e.g. `Ca 1 (06-14)`), `machine`, `batch_id`, `order_id`, `sim` (`big|demo|real`), `date_from`, `date_to` (YYYY-MM-DD, inclusive). Stats are SQL GROUP BY (no record loading): 50k rows < 1 s on CPU (measured in `reports/benchmark.md`).

**Inspection** has new nullable fields: `machine`, `order_id`, `sim_set` (`"big"|null`). `defective` (bool) is added to paged items.

| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/sim/status` | any | – | `{"big_loaded":bool,"n":20000,"seed":42,"generated_at","from","to","batches","orders","machines","label":"MÔ PHỎNG …","real_rows":int}` |
| GET | `/api/inspections/page` | any | filters above + `status`, `decision` (`PASS|FAIL|NEEDS_REVIEW`), `cls` (defect class), `defective` (`1|0`), `cursor` (id from previous `next_cursor`), `limit` (1..200, default 50), `count` (`1` = also return `total`, slower) | `{"items":[Inspection (no agent_trace/explanations)],"next_cursor":int|null,"total":int|absent}` keyset pagination, newest first. Use this for the virtual list; never `/api/inspections?limit=1000` on big data |
| GET | `/api/stats/overview` | any | filters | `{"total","defective","defect_rate","fail_final","pass_final","pending","needs_review_auto","review_rate","n_defects","by_decision":{auto:{..},final:{..}},"by_class":{cls:n},"by_severity":{minor,major,critical},"by_station":[{"key","n","defective","rate"}],"by_shift":[..],"simulated":n,"from","to","took_ms"}` |
| GET | `/api/stats/dimension` | any | `by=batch|station|shift|machine|order|day|class|material_lot` + filters + `sort=rate|n|key` (default `n`), `order=desc|asc`, `min_n` (default 1), `limit` (default 50, ≤500), `offset` | `{"by","total_groups","offset","limit","rows":[{"key","n","defective","rate","n_defects","fail_final"}],"took_ms"}` (`class` rows are `{"key","n"}` defect counts) |
| GET | `/api/stats/timeseries` | any | filters + `bucket=auto|hour|shift|day` (auto picks so ≤ `max_points`, default 240), `max_points` | `{"bucket","points":[{"t":"2026-12-01T14:00","label","n","defective","rate","n_defects"}],"took_ms"}` already aggregated for charts |
| GET | `/api/stats/batches` | any | **changed**: `limit` (default 100), `offset`, `sort=recent|rate|n`, `min_n` | same as before **plus** `"total_batches","offset","limit"`. `pbar` is global. Each batch has the same fields as before |
| GET | `/api/stats/trend` | any | **changed**: optional `days` (last N days) + filters | same rows as before, SQL-based |
| GET | `/api/analytics/spc` | any | **changed**: `last_batches` (default 60) limits p-chart points to the most recent N batches (+ `"total_batches"` in `p_chart`); everything computed by SQL | same shape |
| GET | `/api/alerts` | lead | **changed**: `limit` (default 100), `severity` | same shape; `counts.total` is the full count before limit |
| GET | `/api/glossary` | any | – | `{"terms":[{"term":"SPC","plain":"Theo dõi biến động chất lượng","tip":"một câu giải thích","group":"quality|ai|planning|maintenance|ui","example":"…"}]}` (single source for the Thuật ngữ page, "?" tooltips and the chatbot) |
| GET | `/api/agents` | any | – | `{"agents":[{"id","name_vi","module","role_deterministic":"what code computes","role_llm":"what Trợ lý AI CellGuard explains","endpoints":[..],"status":"ok","last_run":{...}|null,"metrics":{..}}],"llm":bool}` – the MFG-04 agent checklist as data |
| GET | `/api/plan/{id}/options` | lead | – | **Trade-off screen.** `{"plan_id","options":[{"id":"A","name_vi","description","kpi":{weighted_tardiness,total_tardiness_h,makespan_h,late_orders,output_in_horizon},"deferred":[order],"material_shortage":[{"type","shortage"}],"quality_risk":{"level":"none|low|high","detail"},"feasible":bool,"pros":[..],"cons":[..],"is_recommended":bool}],"recommended":"A","recommendation_reason","computed_by":"OR-Tools CP-SAT + rules","note"}` All numbers are from the solver/SQL; `POST /api/plan/{id}/explain` (SSE) now also receives these options for the Trợ lý AI CellGuard explanation |

Scripts (not HTTP): `python scripts/seed_big.py --n 20000 --seed 42 [--reset]`, `python scripts/benchmark.py` (writes `reports/benchmark.md`).

---

## 6. v4 additions (reports, audit log, user menu, About)

Download endpoints accept `?token=<token>` (use a plain `<a href>` / `window.open`). They answer with `Content-Disposition: attachment`.

| Method | Path | Role | Request | Response |
|---|---|---|---|---|
| GET | `/api/lots/{batch_id}/report.csv` | any | – | `text/csv; charset=utf-8` (UTF-8 BOM, opens in Excel). One row per inspection: `id, lot, station, shift, time, auto_decision, final_decision, status, defect_count, defect_classes, max_severity, reviewer, review_note`. 404 if lot unknown |
| GET | `/api/lots/{batch_id}/report.pdf` | any | – | `application/pdf`, A4, Vietnamese text: title, lot code, generated-at, summary (total, PASS/FAIL, pending, defect rate, HITL rate, overridden), defect-class table, severity table, decision table (first 60 rows), SPC verdict for the lot (p-chart UCL), suspect material lots (if any), footer. 404 if unknown |
| GET | `/api/audit/log` | lead | `user`, `action`, `q` (substring in target/old/new), `date_from`, `date_to` (YYYY-MM-DD), `cursor` (id from `next_cursor`), `limit` (1..200, default 50) | `{"items":[{"id","at","user","user_name","action","action_label","target","old","new","summary"}],"next_cursor":int\|null,"total":int,"actions":[{"action","label"}],"users":["lead","worker"]}` newest first. `old`/`new` are parsed JSON (object) when possible else string. `summary` = one Vietnamese sentence, e.g. "Trưởng QC đổi ngưỡng CONF_MIN 0.25 → 0.30" |
| GET | `/api/audit/export.csv` | lead | same filters (no paging) | CSV of up to 5000 rows |
| GET | `/api/me/profile` | any | – | `{"username","name","role","role_label":"Trưởng QC","permissions":["Duyệt ca nghi ngờ",..],"session_expires_at","today":{"inspections":int,"reviews":int},"initials":"TQ"}` for the user menu |
| GET | `/api/about` | any | – | `{"product":"Visual QC Agent","version":"1.0.0","built":"2026-12-07","model":{"name","file","task","classes":[{"cls","label_vi"}],"loaded_at","is_stub":bool},"eval":<reports/eval.json or null>,"dataset":{"name":"BatterySurAD (pin túi)","text":"..."},"data_note":"honest paragraph about simulated/seeded data","llm":{"enabled":bool,"model"},"solver":"OR-Tools CP-SAT","stack":["FastAPI","LangGraph",...],"counts":{"inspections","real","simulated","lots"},"limits":["..."]}` |

Lot codes in seeded data now look like production codes (`PB2412-06`, `B261207-003`); `is_demo`/`sim_set` stay in the DB and in Inspection objects, the UI should not print them per row (honesty lives on the About page).

## Chu kỳ dữ liệu (replay) — chỉ trưởng QC
- `GET /api/replay` → `{auto, cycle_hours, cycle_start, next_reset_at, seconds_to_reset, step, step_seconds, images, has_images, last_reset}`
- `PUT /api/replay` `{auto?: bool, cycle_hours?: number}` (mặc định auto=false, 3 giờ). Ghi nhật ký `settings/replay`.
- `POST /api/replay/reset` xóa HẾT dữ liệu vận hành (kể cả quyết định duyệt, nhật ký), nạp lại lịch sử nền, phát lại từ đầu; để lại đúng 1 dòng nhật ký `replay_reset`. SSE phát thêm sự kiện `{"type":"reset"}`.
- Phát kịch bản: mỗi `REPLAY_STEP_S` giây (mặc định 6) thêm 1 ảnh kiểm từ data/demo_images, cứ 5 bước thêm mẫu rung động 3 máy; lô mới mỗi 60 bước.


## Agent tool-calling (chat)
`POST /api/chat` (SSE) sends extra events when the AI is connected, before the text: `{"type":"meta","agent":true,...}`, then per tool call `{"type":"tool","step":1,"name":"batch_stats","args":{}}` and `{"type":"tool_result","step":1,"name":"batch_stats","summary":"<≤180 chars>"}`; then `delta`… and `{"type":"done","tools":[names]}`. If the AI is off or fails, no tool events: the rule-based flow answers (`meta.agent_fallback`). Tools are read-only (`batch_stats, defect_trend, spc_alerts, vibration_status, trace_batch, plan_status, schedule_whatif (dry-run), search_sop, get_inspection, review_queue (lead)`). Max steps `AGENT_MAX_STEPS`.
`GET /api/settings` adds `"llm":{"provider","model","base_url","gemini_model","key_set","compat_key_set"}`; `GET /api/config` adds `llm_provider`. `POST /api/settings/ai-test` works for both providers (`{"ok","model","models","error","provider"}`). Keys are write-only.
