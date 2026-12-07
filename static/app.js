/* app.js – lõi ứng dụng: phiên, điều hướng, kiểm tra ảnh, trạm trực tiếp, lịch sử, HITL, thống kê */
const COLORS = {pouch_contamination: "#c084fc", pouch_dent: "#f87171", pouch_fold: "#fb923c", pouch_scratch: "#38bdf8"};
const CLASS_VI = {pouch_contamination: "Nhiễm bẩn", pouch_dent: "Vết móp", pouch_fold: "Gấp nếp", pouch_scratch: "Vết xước"};
const DEC_VI = {PASS: "ĐẠT", FAIL: "KHÔNG ĐẠT", NEEDS_REVIEW: "CẦN NGƯỜI KIỂM", PENDING_REVIEW: "CHỜ DUYỆT", REVIEWED: "ĐÃ DUYỆT",
  HOLD: "GIỮ LẠI", minor: "nhẹ", major: "nặng", critical: "nghiêm trọng", RELEASE: "CHO QUA", REJECT: "LOẠI BỎ", PROPOSED: "ĐỀ XUẤT", APPROVED: "ĐÃ DUYỆT", REJECTED: "TỪ CHỐI"};
const SEV_VI = {minor: "nhẹ", major: "nặng", critical: "nghiêm trọng"};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const pct = (v, d = 1) => v == null || isNaN(v) ? "–" : (v * 100).toFixed(d) + "%";
const fmtTime = s => s ? String(s).slice(0, 16).replace("T", " ") : "–";
const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };

let S = JSON.parse(localStorage.getItem("qc_session") || "null");
let CFG = null;

const adminOn = () => sessionStorage.getItem("qc_admin") === "1";
async function api(path, opts = {}) {
  opts.headers = Object.assign({}, opts.headers, S ? {Authorization: "Bearer " + S.token} : {}, adminOn() ? {"X-Admin-Unlock": "1"} : {});
  if (opts.json !== undefined) { opts.body = JSON.stringify(opts.json); opts.headers["Content-Type"] = "application/json"; opts.method = opts.method || "POST"; delete opts.json; }
  const r = await fetch(path, opts);
  if (r.status === 401 && S && !path.endsWith("/login")) { logout(true); throw new Error("Phiên đăng nhập hết hạn"); }
  if (!r.ok) {
    let m = r.status + " " + r.statusText;
    try { const j = await r.json(); m = typeof j.detail === "string" ? j.detail : (j.detail ? JSON.stringify(j.detail) : m); } catch {}
    const e = new Error(m); e.status = r.status; throw e;
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
// đọc luồng SSE qua fetch (hỗ trợ header Authorization, GET hoặc POST)
async function sseFetch(path, opts, onEvent) {
  opts.headers = Object.assign({Accept: "text/event-stream"}, opts.headers, S ? {Authorization: "Bearer " + S.token} : {});
  const r = await fetch(path, opts);
  if (!r.ok) { let m = r.status + ""; try { m = (await r.json()).detail || m; } catch {} const e = new Error(m); e.status = r.status; throw e; }
  const ct = r.headers.get("content-type") || "";
  if (!ct.includes("event-stream") || !r.body) { onEvent({type: "whole", data: await r.text(), contentType: ct}); return; }
  const reader = r.body.getReader(), dec = new TextDecoder(); let buf = "";
  for (;;) {
    const {value, done} = await reader.read(); if (done) break;
    buf += dec.decode(value, {stream: true});
    let i; while ((i = buf.search(/\r?\n\r?\n/)) >= 0) {
      const block = buf.slice(0, i); buf = buf.slice(i).replace(/^\r?\n\r?\n/, "");
      const data = block.split(/\r?\n/).filter(l => l.startsWith("data:")).map(l => l.slice(5).replace(/^ /, "")).join("\n");
      const evName = (block.match(/^event:\s*(.*)$/m) || [])[1];
      if (!data) continue;
      let obj; try { obj = JSON.parse(data); } catch { obj = {type: "delta", text: data}; }
      if (evName && obj && typeof obj === "object" && !obj.type) obj.type = evName;
      onEvent(obj);
    }
  }
}

/* ================= điều hướng view ================= */
document.addEventListener("click", e => {
  const g = e.target.closest("[data-go]"); if (!g) return;
  e.preventDefault(); goto(g.dataset.go);
});
function goto(v) {
  if (v === "login" && S) return enterApp();
  M.showView(v);
  if (v === "login") setTimeout(() => $("#lu")?.focus(), 500);
  history.replaceState(null, "", v === "landing" ? "/" : "#" + v);
}
function updateCta() {
  $$("[data-go=login] span").forEach(s => { if (!s.dataset.orig) s.dataset.orig = s.textContent; s.textContent = S ? "Vào bảng điều khiển" : s.dataset.orig; });
}

/* ================= đăng nhập ================= */
$("#loginForm").onsubmit = async e => {
  e.preventDefault(); const btn = $("#loginBtn"), err = $("#loginErr"); err.textContent = "";
  const f = new FormData(e.target); M.busy(btn, true);
  try {
    S = await api("/api/login", {json: {username: f.get("username").trim(), password: f.get("password")}});
    localStorage.setItem("qc_session", JSON.stringify(S));
    await M.wait(250); enterApp();
  } catch (ex) {
    err.textContent = ex.status === 401 ? "Sai tên đăng nhập hoặc mật khẩu." : "Không kết nối được máy chủ: " + ex.message;
    M.shake($(".login-card"));
  }
  M.busy(btn, false);
};
$$(".acct").forEach(b => b.onclick = () => {
  $("#lu").value = b.dataset.u; $("#lp").value = b.dataset.p; $("#loginForm").requestSubmit();
});
function logout(expired) {
  sessionStorage.removeItem("qc_admin");
  S = null; localStorage.removeItem("qc_session"); sessionStorage.removeItem("qc_chat");
  window.QCStream?.stop(); document.dispatchEvent(new Event("qc:logout"));
  updateCta(); M.showView("login"); $("#chatFab").classList.add("hidden"); $("#chatPanel").hidden = true;
  if (expired === true) M.toast("Phiên đã hết hạn", "Vui lòng đăng nhập lại.", "warn");
}

/* ================= trang (registry) ================= */
const PAGES = {};      // id -> {title, icon, sec, lead, render(el)}
const ORDER = [];
function page(id, def) { PAGES[id] = def; ORDER.push(id); }
window.QC = {adminOn, ORDER, api, sseFetch, page, PAGES, esc, pct, fmtTime, h, $, $$, COLORS, CLASS_VI, DEC_VI, SEV_VI, badge, get S() { return S; }, get CFG() { return CFG; },
  resultCard, openDetail, refreshCounts, setPill, open: openPage};

let curPage = null;
async function enterApp() {
  try { CFG = await api("/api/config"); } catch (e) { if (!S) return; M.toast("Không tải được cấu hình", e.message, "err"); return; }
  if (CFG.classes) Object.assign(CLASS_VI, CFG.classes);
  updateCta(); buildNav();
  const lead = S.role === "lead";
  $("#who").innerHTML = `<div class="avatar">${esc((S.name || S.username || "?")[0].toUpperCase())}</div><div>${esc(S.name || S.username)}<small>${lead ? "Trưởng QC" : "Công nhân trạm QC"}</small></div>`;
  document.dispatchEvent(new Event("qc:config"));
  await M.showView("app");
  $("#chatFab").classList.remove("hidden");
  const want = (location.hash.match(/^#p=(\w+)/) || [])[1];
  openPage(PAGES[want] && allowed(want) ? want : "home");
  refreshCounts();
  document.dispatchEvent(new Event("qc:login"));
}
const allowed = id => PAGES[id].admin ? adminOn() : (!PAGES[id].lead || S.role === "lead");
function buildNav() {
  const nav = $("#tabs"); nav.innerHTML = ""; let sec = null;
  ORDER.filter(allowed).forEach(id => {
    const p = PAGES[id];
    if (p.sec !== sec) { sec = p.sec; nav.append(h(`<div class="sec">${esc(sec)}</div>`)); }
    const b = h(`<button class="tab-btn" data-tab="${id}"><span class="ti">${window.icon(id)}</span>${esc(p.title)}<span class="pill" id="pill-${id}"></span></button>`);
    b.onclick = () => { openPage(id); document.body.classList.remove("nav-open"); };
    nav.append(b);
  });
}
$("#menuBtn").onclick = () => document.body.classList.toggle("nav-open");

async function openPage(id) {
  if (!PAGES[id] || !allowed(id)) return;
  curPage?.cleanup?.();
  $$(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === id));
  $("#pageTitle").textContent = PAGES[id].title;
  const host = $("#pages"), old = host.firstElementChild;
  if (old) { old.classList.add("out"); await M.wait(160); }
  const el = h(`<div class="page" data-page="${id}"></div>`);
  host.replaceChildren(el);
  history.replaceState(null, "", "#p=" + id);
  curPage = {id, cleanup: null};
  try { curPage.cleanup = await PAGES[id].render(el) || null; }
  catch (e) { console.error(e); el.append(h(`<div class="card"><p class="err"></p></div>`)); $(".err", el).textContent = "Lỗi tải trang: " + e.message; }
}
function setPill(id, n, alerting = false) {
  const p = $("#pill-" + id); if (!p) return;
  p.textContent = n ? (n > 99 ? "99+" : n) : "";
  p.parentElement.classList.toggle("alerting", !!(n && alerting));
}
async function refreshCounts() {
  if (S?.role !== "lead") return;
  try { const q = await api("/api/review/queue"); setPill("review", q.length, true); } catch {}
  window.QCOps?.refreshAlerts?.();
}

/* ================= vẽ kết quả (SVG vẽ dần) ================= */
const imgCache = new Map();
async function imageURL(id) {
  if (imgCache.has(id)) return imgCache.get(id);
  const p = fetch(`/api/images/${id}`, {headers: {Authorization: "Bearer " + S.token}})
    .then(r => { if (!r.ok) throw new Error("ảnh " + r.status); return r.blob(); }).then(b => URL.createObjectURL(b));
  imgCache.set(id, p); p.catch(() => imgCache.delete(id)); return p;
}
function vizEl(rec, {cover = false, animate = true} = {}) {
  const box = h(`<div class="viz"><div class="skel img"></div></div>`);
  imageURL(rec.id).then(url => {
    const img = new Image(); img.alt = rec.orig_name || "";
    img.onload = () => {
      img.onload = null;   // chuyển img sang document khác có thể bắn lại load
      const W = img.naturalWidth, H = img.naturalHeight;
      const inner = document.createElement("div"); inner.className = "viz-in";   // khung bao sát ảnh: overlay luôn khớp ảnh, dọc hay ngang
      inner.append(img, overlay(rec, W, H, false, animate));
      if (animate && !M.RM) { const sl = document.createElement("div"); sl.className = "scanline"; inner.append(sl); }
      box.classList.toggle("portrait", H > W); box.replaceChildren(inner);
    };
    img.src = url;
  }).catch(() => box.replaceChildren(h(`<div class="empty">Không tải được ảnh này. Thử đóng rồi mở lại.</div>`)));
  return box;
}
function overlay(rec, W, H, cover, animate) {
  const fs = Math.max(11, Math.round(W / 42)), sw = Math.max(2, W / 260);
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio", cover ? "xMidYMid slice" : "none");
  let html = "";
  (rec.detections || []).forEach((d, i) => {
    const c = COLORS[d.cls] || "#facc15", delay = (animate ? 0.35 + i * 0.28 : 0) + "s";
    const cls = animate ? "draw" : "", dash = d.ambiguous ? `stroke-dasharray="${sw * 4} ${sw * 3}"` : "";
    if (d.polygon && d.polygon.length > 2) {
      const pts = d.polygon.map(p => p.join(",")).join(" ");
      html += `<polygon points="${pts}" fill="${c}" fill-opacity=".22" class="${animate ? "fill-in" : ""}" style="--delay:${delay}" stroke="none"/>`;
      html += `<polygon points="${pts}" fill="none" stroke="${c}" stroke-width="${sw}" ${animate && !d.ambiguous ? 'pathLength="1"' : ""} class="${d.ambiguous ? "fill-in" : cls}" ${dash} style="--delay:${delay};--len:1" stroke-linejoin="round"/>`;
    }
    const [x1, y1, x2, y2] = d.box || [0, 0, 0, 0];
    html += `<rect x="${x1}" y="${y1}" width="${x2 - x1}" height="${y2 - y1}" rx="${sw}" fill="none" stroke="${c}" stroke-width="${sw}" ${animate && !d.ambiguous ? 'pathLength="1"' : ""} class="${d.ambiguous ? "fill-in" : cls}" ${dash} style="--delay:${delay};--len:1"/>`;
    const label = `${i + 1}. ${d.label_vi || CLASS_VI[d.cls] || d.cls} ${Math.round((d.conf || 0) * 100)}% · ${SEV_VI[d.severity] || d.severity || ""}`;
    const tw = label.length * fs * 0.56 + 10, ty = y1 - fs - 8 < 0 ? Math.min(y2 + 2, H - fs - 8) : y1 - fs - 8, lx = Math.max(0, Math.min(x1, W - tw));
    html += `<g class="${animate ? "lbl-pop" : ""}" style="--delay:${(animate ? 0.9 + i * 0.28 : 0)}s"><rect x="${lx}" y="${ty}" width="${tw}" height="${fs + 8}" rx="${fs * .3}" fill="${c}"/>
      <text x="${lx + 5}" y="${ty + fs + 1}" font-size="${fs}" font-weight="700" fill="#0b1020" font-family="system-ui,sans-serif">${esc(label)}</text></g>`;
  });
  svg.innerHTML = html; return svg;
}
function badge(code, cls = "") { return code ? `<span class="badge b-${esc(code)} ${cls}">${esc(DEC_VI[code] || code)}</span>` : ""; }
function legend() {
  return `<div class="legend">${Object.entries(COLORS).map(([k, c]) => `<span><i style="background:${c}"></i>${esc(CLASS_VI[k] || k)}</span>`).join("")}<span>nét đứt = mơ hồ (dưới CONF_HIGH)</span></div>`;
}
function traceHtml(tr) {
  if (!tr || !tr.length) return "";
  if (typeof tr === "string") { try { tr = JSON.parse(tr); } catch { return ""; } }
  return `<div class="timeline stagger">${tr.map((n, i) => `${i ? '<span class="tl-arrow">→</span>' : ""}<span class="tl-node" style="--i:${i}" title="${esc(n.summary || n.note || "")}"><b>${esc(n.node || n.name)}</b> ${n.ms != null ? Math.round(n.ms) + " ms" : ""}</span>`).join("")}</div>`;
}

function resultCard(rec, {review = false, animate = true} = {}) {
  const dets = rec.detections || [];
  const final = rec.final_decision ? `<span class="meta">Quyết định cuối:</span> ${badge(rec.final_decision)}` : (rec.status && rec.status !== rec.auto_decision ? badge(rec.status) : "");
  const el = h(`<div class="card result">
    <div class="vizcol"></div>
    <div>
      <div class="dec-head">${badge(rec.auto_decision, "dec-big pop")} ${final} ${rec.station_signal ? `<span class="signal ${esc(rec.station_signal)}" title="Tín hiệu gửi trạm"><i></i>${esc(DEC_VI[rec.station_signal] || rec.station_signal)}</span>` : ""}${rec.fail_safe ? '<span class="badge b-alarm" title="Ảnh không xử lý được, hệ thống chuyển cho người kiểm">Cần người kiểm</span>' : ""}</div>
      <div class="meta">#${rec.id} · ${esc(rec.orig_name)} · lô <b>${esc(rec.batch_id)}</b> · trạm ${esc(rec.station)} · ${esc(rec.shift || "")}</div>
      <div class="meta">${esc(fmtTime(rec.created_at))} · ${rec.latency_ms ?? "–"} ms</div>
      ${rec.decision_reason ? `<p style="margin:8px 0 2px">${esc(rec.decision_reason)}</p>` : ""}
      ${rec.agent_trace && rec.agent_trace.length ? `<details class="more"><summary>Xem chi tiết các bước xử lý</summary>${traceHtml(rec.agent_trace)}</details>` : ""}
      <div class="det-list stagger">${dets.length ? dets.map((d, i) => `<div class="det-item" style="--i:${i}"><i class="sw" style="background:${COLORS[d.cls] || "#facc15"}"></i>
          <span>${i + 1}. <b>${esc(d.label_vi || CLASS_VI[d.cls] || d.cls)}</b></span>${badge(d.severity)}${d.ambiguous ? '<span class="badge b-NEEDS_REVIEW">mơ hồ</span>' : ""}
          <span class="bar"><i data-w="${Math.round((d.conf || 0) * 100)}"></i></span><span class="mono">${Math.round((d.conf || 0) * 100)}%</span></div>`).join("")
        : `<div class="det-item">Không phát hiện lỗi trên bề mặt.</div>`}</div>
      <details class="more"><summary>Xem chi tiết lý do quyết định</summary><pre class="expl">${esc(rec.explanation || "")}</pre></details>
      <div class="ai-box"></div>
      <div class="row"><button class="btn sm aiBtn">Giải thích bằng AI</button>${dets.length ? `<button class="btn sm rcaBtn">Phân tích nguyên nhân (5-Whys)</button>` : ""}</div>
      ${rec.reviewer ? `<p class="meta">Duyệt bởi ${esc(rec.reviewer)} lúc ${esc(fmtTime(rec.reviewed_at))}: ${esc(rec.review_note || "")}</p>` : ""}
      ${review ? `<label class="lbl" style="margin-top:12px">Ghi chú của Trưởng QC<textarea rows="2" class="note" placeholder="Lý do quyết định…"></textarea></label>
        <div class="row" style="margin-top:10px"><button class="btn pass okBtn"><span>✓ Chấp nhận (PASS)</span></button><button class="btn fail ngBtn"><span>✕ Loại bỏ (FAIL)</span></button></div>` : ""}
    </div></div>`);
  const vc = $(".vizcol", el), v2d = h(`<div class="v2d"></div>`), v3d = h(`<div class="v3d" hidden></div>`);
  v2d.append(vizEl(rec, {animate}), h(legend()));
  const tabs = h(`<div class="viz-tabs"><button type="button" class="vt active" data-v="2d">Ảnh 2D</button><button type="button" class="vt" data-v="3d" title="Xem cell dạng 3D, kéo chuột để xoay">Xem 3D</button></div>`);
  vc.append(tabs, v2d, v3d);
  let c3 = null;
  tabs.onclick = async e => {
    const b = e.target.closest(".vt"); if (!b) return;
    $$(".vt", tabs).forEach(x => x.classList.toggle("active", x === b));
    const is3 = b.dataset.v === "3d"; v2d.hidden = is3; v3d.hidden = !is3;
    if (is3 && !c3) {
      v3d.innerHTML = '<div class="empty">Đang dựng mô hình 3D…</div>';
      try {
        const url = await imageURL(rec.id);
        const im = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
        const mod = await import("./cell3d.js");
        c3 = await mod.mountCell3D(v3d, {imageUrl: url, detections: rec.detections || [], width: im.naturalWidth, height: im.naturalHeight, classNames: CLASS_VI});
        el._c3 = c3;
      } catch (ex) { v3d.innerHTML = `<div class="empty">Không dựng được 3D: ${esc(ex.message || ex)}</div>`; }
    }
  };
  requestAnimationFrame(() => setTimeout(() => $$(".bar i", el).forEach(b => b.style.setProperty("--w", b.dataset.w / 100)), 60));
  const ai = $(".ai-box", el);
  if (rec.explanation_llm) ai.innerHTML = aiHtml(rec.explanation_llm, rec.explanation_llm_source);
  $(".aiBtn", el).onclick = e => explainAI(rec, ai, e.currentTarget);
  const rb = $(".rcaBtn", el);
  if (rb) rb.onclick = async () => {
    M.busy(rb, true, "Đang phân tích…");
    try { const r = await api(`/api/inspections/${rec.id}/analyze`, {method: "POST"}); ai.innerHTML = ""; await typeInto(ai, r.text, r.source); }
    catch (ex) { M.toast("Lỗi phân tích", ex.message, "err"); }
    M.busy(rb, false, "Phân tích lại");
  };
  if (review) {
    const go = async (dec, btn) => {
      $$("button", el).forEach(b => b.disabled = true); M.busy(btn, true);
      try {
        await api(`/api/review/${rec.id}`, {json: {decision: dec, note: $(".note", el).value}});
        M.toast("Đã duyệt #" + rec.id, dec === "PASS" ? "Chấp nhận, cho qua." : "Loại bỏ, trạm nhận tín hiệu REJECT.", dec === "PASS" ? "ok" : "warn");
        el.style.transition = "opacity var(--dur-2) var(--ease), transform var(--dur-2) var(--ease)"; el.style.opacity = 0; el.style.transform = "translateX(60px)";
        setTimeout(() => { el.remove(); document.dispatchEvent(new Event("qc:reviewed")); }, 360); refreshCounts();
      } catch (ex) { M.toast("Không duyệt được", ex.message, "err"); $$("button", el).forEach(b => b.disabled = false); M.busy(btn, false); }
    };
    $(".okBtn", el).onclick = e => go("PASS", e.currentTarget); $(".ngBtn", el).onclick = e => go("FAIL", e.currentTarget);
  }
  return el;
}
function aiHtml(text, src) {
  return `<div class="meta">Nguồn: ${src && String(src).startsWith("gemini") ? "Trợ lý AI CellGuard" : "theo luật / mẫu FMEA"} · chỉ là giải thích, không thay đổi quyết định</div><pre class="expl">${esc(text)}</pre>`;
}
async function typeInto(box, text, src) {
  box.innerHTML = `<div class="meta">Nguồn: ${src && String(src).startsWith("gemini") ? "Trợ lý AI CellGuard" : "theo luật / mẫu FMEA"} · giả thuyết, cần QC xác nhận</div><pre class="expl"></pre>`;
  await M.typeText($("pre", box), text || "", {perFrame: 3});
}
// Giải thích AI: thử stream SSE, rồi tới cột explanation_llm (nền), cuối cùng là /analyze
async function explainAI(rec, box, btn) {
  M.busy(btn, true, "Đang viết…");
  box.innerHTML = `<div class="meta">Trợ lý đang viết…</div><pre class="expl"><span class="typing"><i></i><i></i><i></i></span></pre>`;
  const pre = $("pre", box); let typer = null, src = "";
  try {
    await sseFetch(`/api/inspections/${rec.id}/explain`, {method: "POST"}, ev => {
      if (ev.type === "meta") src = ev.llm ? "gemini" : "";
      else if (ev.type === "error") M.toast("Trợ lý AI lỗi, dùng giải thích theo mẫu", ev.message || "", "warn");
      else if (ev.type === "delta") { if (!typer) { pre.innerHTML = ""; typer = new M.Typer(pre, {perFrame: 2}); } typer.push(ev.text || ""); }
      else if (ev.type === "whole") { let j = {}; try { j = JSON.parse(ev.data); } catch {} const t = j.text || j.explanation_llm || j.explanation || ev.data;
        src = j.source || src; pre.innerHTML = ""; typer = new M.Typer(pre, {perFrame: 3}); typer.push(t); }
    });
    if (typer) { typer.end(); await typer.finished; }
    $(".meta", box).textContent = `Nguồn: ${src.startsWith("gemini") ? "Trợ lý AI CellGuard" : "theo luật"} · chỉ là giải thích, không thay đổi quyết định`;
  } catch (ex) {
    try {
      const r = await api(`/api/inspections/${rec.id}`);
      if (r.explanation_llm) await typeInto(box, r.explanation_llm, r.explanation_llm_source || "");
      else { const a = await api(`/api/inspections/${rec.id}/analyze`, {method: "POST"}); await typeInto(box, a.text, a.source); }
    } catch (e2) { box.innerHTML = ""; M.toast("Không lấy được giải thích AI", e2.message, "err"); }
  }
  M.busy(btn, false, "Giải thích lại");
}
function disposeDetail3D() { const c = $("#detailBody").firstElementChild; c?._c3?.dispose?.(); if (c) c._c3 = null; }
function openDetail(rec, opts) { disposeDetail3D(); const b = $("#detailBody"); b.replaceChildren(resultCard(rec, opts)); $("#detailDlg").showModal(); }
$("#detailDlg").addEventListener("close", disposeDetail3D);
$("[data-close]").onclick = () => $("#detailDlg").close();
$("#detailDlg").addEventListener("click", e => { if (e.target.id === "detailDlg") e.target.close(); });

/* ================= TRANG: Kiểm tra ảnh ================= */
page("inspect", {title: "Kiểm tra ảnh", icon: "◎", sec: "Trạm QC", render(el) {
  const batch = localStorage.getItem("qc_batch") || "B" + new Date().toISOString().slice(2, 10).replace(/-/g, "") + "-001";
  el.innerHTML = `<form class="card" id="inspectForm">
      <div class="row">
        <label class="lbl">Mã lô<input name="batch_id" required value="${esc(batch)}"></label>
        <label class="lbl">Trạm<input name="station" value="${esc(localStorage.getItem("qc_station") || "QC-01")}"></label>
        <div class="grow"></div>
        <button class="btn primary" id="inspectBtn"><span>Kiểm tra</span></button>
      </div>
      <label class="drop" id="drop" style="display:block;margin-top:14px"><input type="file" name="files" accept="image/*" multiple hidden>
        <div style="font-size:30px">⇪</div><div><b>Chọn ảnh</b> hoặc kéo thả vào đây (nhiều ảnh)</div><div class="meta" id="fileInfo">JPG/PNG từ camera trạm</div></label>
      <div class="progress indet hidden" id="inspProg" style="margin-top:12px"><i></i></div>
    </form><div id="inspectResults"></div>`;
  const form = $("#inspectForm", el), input = $("input[type=file]", el), drop = $("#drop", el), info = $("#fileInfo", el);
  const showFiles = () => info.textContent = input.files.length ? `${input.files.length} ảnh: ${[...input.files].map(f => f.name).slice(0, 4).join(", ")}${input.files.length > 4 ? "…" : ""}` : "JPG/PNG từ camera trạm";
  input.onchange = showFiles;
  ["dragover", "dragenter"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => { input.files = e.dataTransfer.files; showFiles(); });
  form.onsubmit = async e => {
    e.preventDefault();
    if (!input.files.length) { M.shake(drop); return M.toast("Chưa chọn ảnh", "Hãy chọn ít nhất 1 ảnh.", "warn"); }
    const fd = new FormData(form); localStorage.setItem("qc_batch", fd.get("batch_id")); localStorage.setItem("qc_station", fd.get("station"));
    const btn = $("#inspectBtn", el), res = $("#inspectResults", el), n = input.files.length;
    M.busy(btn, true); $("#inspProg", el).classList.remove("hidden");
    const skels = [...Array(Math.min(n, 3))].map(() => h(`<div class="card result"><div class="skel img"></div><div><div class="skel line w40"></div><div class="skel line"></div><div class="skel line w60"></div><div class="skel line"></div></div></div>`));
    res.prepend(...skels);
    try {
      const out = await api("/api/inspect", {method: "POST", body: fd});
      skels.forEach(s => s.remove());
      const list = Array.isArray(out) ? out : (out.results || [out]);
      list.slice().reverse().forEach(r => res.prepend(resultCard(r)));
      const c = list.reduce((a, r) => (a[r.auto_decision] = (a[r.auto_decision] || 0) + 1, a), {});
      M.toast(`Đã kiểm ${list.length} ảnh`, `PASS ${c.PASS || 0} · FAIL ${c.FAIL || 0} · cần người kiểm ${c.NEEDS_REVIEW || 0}`, c.NEEDS_REVIEW ? "warn" : "ok");
      input.value = ""; showFiles(); refreshCounts();
    } catch (ex) { skels.forEach(s => s.remove()); M.toast("Kiểm tra lỗi", ex.message, "err"); }
    M.busy(btn, false); $("#inspProg", el).classList.add("hidden");
  };
}});

/* ================= TRANG: Trạm trực tiếp (SSE) ================= */
const QCStream = window.QCStream = (() => {
  let ctrl = null, listeners = new Set(), retry = 0, active = false;
  async function loop() {
    while (active) {
      ctrl = new AbortController();
      try {
        await sseFetch("/api/stream/inspections", {signal: ctrl.signal}, ev => {
          retry = 0; listeners.forEach(f => f({type: "status", ok: true}));
          if (!ev || ev.type === "ping") return;
          if (ev.type === "inspection" && ev.item) listeners.forEach(f => f({type: "rec", rec: ev.item}));
          else listeners.forEach(f => f(ev));
        });
      } catch (e) { if (!active || e.name === "AbortError") break; listeners.forEach(f => f({type: "status", ok: false, err: e.message})); }
      if (!active) break;
      await M.wait(Math.min(10000, 1500 * ++retry));
    }
  }
  return {
    on(f) { listeners.add(f); if (!active) { active = true; loop(); } return () => listeners.delete(f); },
    stop() { active = false; ctrl?.abort(); listeners.clear(); }
  };
})();
document.addEventListener("qc:login", () => QCStream.on(ev => {   // thông báo toàn cục
  if (ev.type === "rec") { if (S?.role === "lead" && ev.rec.auto_decision === "NEEDS_REVIEW") { refreshCounts(); } }
  const it = ev.item || {};
  if (S?.role !== "lead") return;
  if (ev.type === "alert") { M.toast("⚠ Cảnh báo mới: " + (it.target || ""), it.message || it.rule || "", "warn", 6500); refreshCounts(); }
  if (ev.type === "plan") { M.toast("Phương án lập lịch mới #" + it.id, `${it.trigger || ""} · solver ${it.solver_status || ""} · chờ bạn duyệt`, "warn", 7000); window.QCOps?.planBadge?.(); }
  if (ev.type === "agent_run") M.toast("Đa tác tử đã chạy xong", (it.steps || []).map(s => s.agent).join(" → "), "info", 5000);
  if (ev.type === "review") refreshCounts();
}));

page("live", {title: "Trạm trực tiếp", icon: "⦿", sec: "Trạm QC", render(el) {
  el.innerHTML = `<div class="card"><div class="row" style="align-items:center">
      <div><h3 style="margin:0"><i class="dot" id="liveDot"></i> Luồng ảnh từ camera trạm</h3>
      <div class="meta" id="liveStatus">Đang kết nối…</div></div><div class="grow"></div>
      <label class="lbl">Trạm<input id="sigStation" value="${esc(localStorage.getItem("qc_station") || "QC-01")}" style="width:110px"></label>
      <div><div class="meta">Tín hiệu cho trạm</div><span class="signal HOLD" id="sig"><i></i>…</span></div></div>
      <p class="hint" style="margin:10px 0 0">Ảnh camera trạm gửi vào sẽ tự được kiểm tra và hiện ở đây. Tín hiệu gửi trạm: GIỮ LẠI khi chờ, CHO QUA khi đạt; LOẠI BỎ chỉ phát ra sau khi Trưởng QC duyệt.</p></div>
    <div class="kpis"><div class="kpi"><span>Đã nhận</span><b id="lvN">0</b></div><div class="kpi green"><span>PASS</span><b id="lvP">0</b></div>
      <div class="kpi red"><span>FAIL</span><b id="lvF">0</b></div><div class="kpi amber"><span>Cần người kiểm</span><b id="lvR">0</b></div><div class="kpi"><span>Latency gần nhất</span><b id="lvL">–</b></div></div>
    <div class="thumbs" id="liveGrid"><div class="empty" id="liveEmpty"><span class="ei">⦿</span><b>Chưa có ảnh mới từ trạm.</b><br>Khi camera trạm chụp ảnh, kết quả sẽ hiện ở đây ngay lập tức. Bạn cũng có thể vào "Kiểm tra ảnh pin" để chọn ảnh thủ công.</div></div>`;
  const cnt = {N: 0, P: 0, F: 0, R: 0}, grid = $("#liveGrid", el);
  const off = QCStream.on(ev => {
    if (ev.type === "status") { $("#liveDot", el).className = "dot " + (ev.ok ? "live" : "red"); $("#liveStatus", el).textContent = ev.ok ? "Đã kết nối luồng SSE" : "Mất kết nối, đang thử lại… " + (ev.err || ""); return; }
    if (ev.type !== "rec") return;
    const r = ev.rec; $("#liveEmpty", el)?.remove();
    $("#liveDot", el).className = "dot live"; $("#liveStatus", el).textContent = "Đã kết nối · ảnh mới lúc " + fmtTime(r.created_at).slice(11);
    cnt.N++; if (r.auto_decision === "PASS") cnt.P++; else if (r.auto_decision === "FAIL") cnt.F++; else cnt.R++;
    $("#lvN", el).textContent = cnt.N; $("#lvP", el).textContent = cnt.P; $("#lvF", el).textContent = cnt.F; $("#lvR", el).textContent = cnt.R;
    $("#lvL", el).textContent = (r.latency_ms ?? "–") + " ms";
    const t = thumb(r); t.classList.add("live-in"); grid.prepend(t);
    while (grid.children.length > 40) grid.lastChild.remove();
    if (r.station && $("#sigStation", el) !== document.activeElement) $("#sigStation", el).value = r.station;
    pollSignal();
  });
  // giữ kết nối hiển thị "đã kết nối" khi server gửi comment/ping
  setTimeout(() => { if ($("#liveStatus", el)?.textContent === "Đang kết nối…") { $("#liveStatus", el).textContent = "Đã mở luồng, chờ ảnh mới…"; $("#liveDot", el).className = "dot live"; } }, 1500);
  async function pollSignal() {
    const st = $("#sigStation", el)?.value; if (!st) return;
    try { const s = await api(`/api/station/${encodeURIComponent(st)}/signal`); const sig = s.signal || s.value || "HOLD";
      const e = $("#sig", el); e.className = "signal " + sig; e.innerHTML = `<i></i>${esc(DEC_VI[sig] || sig)}${s.inspection_id ? " · #" + s.inspection_id : ""}`; }
    catch { $("#sig", el).innerHTML = "<i></i>không rõ"; }
  }
  pollSignal(); const iv = setInterval(pollSignal, 4000); $("#sigStation", el).onchange = pollSignal;
  // nạp vài ảnh gần nhất
  api("/api/inspections?limit=8").then(rows => { if (rows.length && !cnt.N) { $("#liveEmpty", el)?.remove(); M.stagger(grid); rows.forEach(r => grid.append(thumb(r))); } }).catch(() => {});
  return () => { off(); clearInterval(iv); };
}});
function thumb(r) {
  const t = h(`<div class="thumb"><div class="tm"><span class="meta">#${r.id} · ${esc(r.batch_id)}</span>${badge(r.final_decision || r.auto_decision || r.status)}</div>
    <div class="meta">${(r.detections || []).length} lỗi · ${esc(r.station || "")} · ${esc(fmtTime(r.created_at).slice(5))}</div></div>`);
  t.prepend(vizEl(r, {animate: true}));
  t.onclick = () => openDetail(r);
  return t;
}

/* ================= TRANG: Lịch sử ================= */
page("history", {title: "Lịch sử kiểm tra", icon: "☰", sec: "Trạm QC", render(el) {
  el.innerHTML = `<div class="card row"><label class="lbl">Mã lô<input id="hB" placeholder="tất cả"></label>
    <label class="lbl">Trạng thái<select id="hS"><option value="">Tất cả</option><option value="PASS">PASS</option><option value="FAIL">FAIL</option><option value="PENDING_REVIEW">Chờ duyệt</option><option value="REVIEWED">Đã duyệt</option></select></label>
    <button class="btn" id="hGo"><span>Lọc</span></button></div><div id="hList"></div>`;
  const load = async () => {
    const q = new URLSearchParams({limit: 120}); if ($("#hB", el).value) q.set("batch_id", $("#hB", el).value.trim()); if ($("#hS", el).value) q.set("status", $("#hS", el).value);
    const list = $("#hList", el); list.innerHTML = `<div class="thumbs">${'<div class="skel img"></div>'.repeat(6)}</div>`;
    const rows = await api("/api/inspections?" + q);
    if (!rows.length) return list.innerHTML = `<div class="empty"><span class="ei">☰</span><b>Chưa có ảnh nào khớp bộ lọc.</b><br>Thử bỏ bớt bộ lọc, hoặc vào "Kiểm tra ảnh pin" để kiểm tra ảnh đầu tiên.</div>`;
    const g = h(`<div class="thumbs"></div>`); rows.forEach(r => g.append(thumb(r))); M.stagger(g); list.replaceChildren(g);
  };
  $("#hGo", el).onclick = load; load();
}});

/* ================= TRANG: Duyệt HITL ================= */
page("review", {title: "Duyệt HITL", icon: "✋", sec: "Trưởng QC", lead: true, render(el) {
  el.innerHTML = `<div class="banner ok" style="margin:0 0 14px">Sản phẩm mơ hồ hoặc có lỗi nghiêm trọng chỉ được loại bỏ sau khi Trưởng QC duyệt. Mọi quyết định đều được ghi vào nhật ký kiểm toán.</div><div id="rList"></div>`;
  const load = async () => {
    const q = await api("/api/review/queue"); setPill("review", q.length, true);
    const list = $("#rList", el);
    if (!q.length) return list.innerHTML = `<div class="empty"><span class="ei">✓</span><b>Chưa có ca nào chờ duyệt.</b><br>Khi hệ thống nghi ngờ một ảnh hoặc thấy lỗi nặng, ca đó sẽ hiện ở đây để bạn quyết định.</div>`;
    list.replaceChildren(...q.map(r => resultCard(r, {review: true}))); M.stagger(list);
  };
  const onRev = async () => { if (!$("#rList .card", el)) load(); };
  document.addEventListener("qc:reviewed", onRev);
  load(); return () => document.removeEventListener("qc:reviewed", onRev);
}});

/* ================= TRANG: Thống kê lô ================= */
const charts = new Set();
function mkChart(canvas, cfg) {
  if (!window.Chart) { canvas.replaceWith(h(`<p class="hint">Không tải được Chart.js.</p>`)); return null; }
  Chart.defaults.color = CV("muted"); Chart.defaults.borderColor = CV("line"); Chart.defaults.font.family = "Inter,Segoe UI,system-ui,sans-serif";
  cfg.options = Object.assign({responsive: true, maintainAspectRatio: false, animation: {duration: M.RM ? 0 : 400, easing: "easeOutQuart"},
    plugins: {legend: {labels: {boxWidth: 12, usePointStyle: true}}}, interaction: {mode: "index", intersect: false}}, cfg.options || {});
  const c = new Chart(canvas, cfg); charts.add(c); return c;
}
window.QC.mkChart = mkChart;
function killCharts() { charts.forEach(c => c.destroy()); charts.clear(); }
window.QC.killCharts = killCharts;

page("stats", {title: "Thống kê lô", icon: "▤", sec: "Phân tích", render(el) {
  el.innerHTML = `<div class="kpis" id="sK">${'<div class="kpi"><div class="skel line"></div><div class="skel line w60"></div></div>'.repeat(6)}</div>
    <div class="card"><h3>p-chart tỉ lệ lỗi theo lô <small>p̄ ± 3σ, điểm đỏ = vượt UCL</small></h3><div class="chart-box"><canvas id="pc"></canvas></div></div>
    <div class="grid2"><div class="card"><h3>Lỗi theo loại</h3><div class="chart-box sm"><canvas id="cls"></canvas></div></div>
      <div class="card"><h3>Mật độ lỗi theo ca <small>cảnh báo &gt; TB + 2σ</small></h3><div class="chart-box sm"><canvas id="tr"></canvas></div></div></div>
    <div class="card"><h3>Bảng theo lô</h3><div class="tbl-wrap" id="sT"></div></div>`;
  (async () => {
    const [b, t] = await Promise.all([api("/api/stats/batches"), api("/api/stats/trend").catch(() => [])]);
    const B = b.batches || [], TR = Array.isArray(t) ? t : (t.buckets || t.trend || []);
    const tot = B.reduce((a, s) => (a.n += s.total, a.f += (s.final?.FAIL || 0), a.p += (s.pending || 0), a.r += (s.auto?.NEEDS_REVIEW || 0), a), {n: 0, f: 0, p: 0, r: 0});
    const al = B.filter(s => s.alert).length + TR.filter(x => x.alert).length;
    $("#sK", el).innerHTML = `<div class="kpi"><span>Tổng sản phẩm</span><b data-count="${tot.n}">0</b></div><div class="kpi red"><span>FAIL cuối</span><b data-count="${tot.f}">0</b></div>
      <div class="kpi"><span>Tỉ lệ lỗi TB (p̄)</span><b data-count="${((b.pbar || 0) * 100).toFixed(2)}" data-dec="1" data-suffix="%">0</b></div>
      <div class="kpi amber"><span>Đã chuyển HITL</span><b data-count="${tot.r}">0</b></div><div class="kpi amber"><span>Đang chờ duyệt</span><b data-count="${tot.p}">0</b></div>
      <div class="kpi ${al ? "red" : "green"} ${al ? "pulse-red" : ""}"><span>Cảnh báo</span><b data-count="${al}">0</b></div>`;
    M.stagger($("#sK", el)); M.countAll($("#sK", el));
    const lab = B.map(s => s.batch_id);
    mkChart($("#pc", el), {type: "line", data: {labels: lab, datasets: [
      {label: "Tỉ lệ lỗi", data: B.map(s => (s.defect_rate ?? s.fail_rate) * 100), borderColor: CV("accent"), backgroundColor: "rgba(34,211,238,.12)", fill: true, tension: 0,
        pointRadius: B.map(s => s.alert ? 7 : 4), pointBackgroundColor: B.map(s => s.alert ? CV("fail") : CV("accent")), pointBorderColor: B.map(s => s.alert ? "#fecaca" : CV("accent"))},
      {label: "UCL", data: B.map(s => (s.ucl ?? 0) * 100), borderColor: CV("fail"), borderDash: [6, 4], pointRadius: 0, stepped: "middle", fill: false},
      {label: "p̄", data: B.map(() => (b.pbar || 0) * 100), borderColor: CV("c2"), borderDash: [2, 3], pointRadius: 0, fill: false},
      ...(B.some(s => s.lcl != null) ? [{label: "LCL", data: B.map(s => (s.lcl ?? 0) * 100), borderColor: CV("review"), borderDash: [6, 4], pointRadius: 0, stepped: "middle", fill: false}] : [])]},
      options: {scales: {y: {beginAtZero: true, ticks: {callback: v => v + "%"}}}}});
    const cls = Object.keys(CLASS_VI).filter(k => COLORS[k]);
    mkChart($("#cls", el), {type: "bar", data: {labels: cls.map(c => CLASS_VI[c]), datasets: [{label: "Số lỗi", data: cls.map(c => B.reduce((a, s) => a + (s.defects?.[c] || 0), 0)), backgroundColor: cls.map(c => COLORS[c]), borderRadius: 6}]},
      options: {plugins: {legend: {display: false}}}});
    mkChart($("#tr", el), {type: "bar", data: {labels: TR.map(x => `${String(x.day).slice(5)} ${String(x.shift).split(" (")[0]}`), datasets: [
      {label: "Lỗi/sản phẩm", data: TR.map(x => +(x.n_defects / Math.max(1, x.total)).toFixed(3)), backgroundColor: TR.map(x => x.alert ? "#ef4444" : "rgba(99,102,241,.75)"), borderRadius: 5}]},
      options: {plugins: {legend: {display: false}}}});
    const cl = cls;
    $("#sT", el).innerHTML = `<table><tr><th>Lô</th><th class="num">SP</th><th class="num">PASS</th><th class="num">FAIL</th><th class="num">Chờ</th><th class="num">Tỉ lệ lỗi</th><th class="num">Tỉ lệ FAIL đã chốt</th><th class="num">UCL</th>${cl.map(c => `<th class="num">${esc(CLASS_VI[c])}</th>`).join("")}<th class="num">critical</th><th>Gần nhất</th>${S.role === "lead" ? "<th></th>" : ""}</tr>
      ${B.map(s => `<tr class="${s.alert ? "alert" : ""}"><td><b>${esc(s.batch_id)}</b> ${s.alert ? '<span class="badge b-alarm">vượt UCL</span>' : ""}</td><td class="num">${s.total}</td><td class="num">${s.final?.PASS || 0}</td><td class="num">${s.final?.FAIL || 0}</td><td class="num">${s.pending || 0}</td><td class="num"><b>${pct(s.defect_rate ?? s.fail_rate)}</b></td><td class="num">${pct(s.fail_rate)}</td><td class="num">${pct(s.ucl)}</td>
        ${cl.map(c => `<td class="num">${s.defects?.[c] || 0}</td>`).join("")}<td class="num">${s.severity?.critical || 0}</td><td>${esc(fmtTime(s.last_at))}</td>
        ${S.role === "lead" ? `<td><button class="btn sm" data-trace="${esc(s.batch_id)}">Truy vết &amp; RCA →</button></td>` : ""}</tr>`).join("")}</table>`;
    M.stagger($("#sT tbody", el) || $("#sT table", el));
    $$("[data-trace]", el).forEach(b => b.onclick = () => { sessionStorage.setItem("qc_trace", b.dataset.trace); openPage("trace"); });
  })().catch(e => M.toast("Lỗi tải thống kê", e.message, "err"));
  return killCharts;
}});

// khởi động
window.addEventListener("DOMContentLoaded", () => {
  updateCta(); M.observe();
  const hs = location.hash;
  if (S && hs.startsWith("#p=")) { enterApp(); }
  else if (hs === "#login") M.showView("login", {instant: true});
  M.countAll($(".hero-stats"));
});
document.addEventListener("keydown", e => { if (e.key === "Escape") document.body.classList.remove("nav-open"); });

// panel "Bối cảnh và nguồn dữ liệu"
document.addEventListener("click", e => {
});
