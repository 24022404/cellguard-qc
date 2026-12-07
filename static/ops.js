/* ops.js – màn Trưởng QC: SPC & cảnh báo, bảo trì FFT, truy vết & RCA, lập lịch OR-Tools, đa tác tử, cài đặt */
(() => {
const {api, sseFetch, page, esc, pct, fmtTime, h, $, $$, COLORS, CLASS_VI, badge, mkChart, killCharts} = window.QC;
const fx = (v, d = 2) => v == null || isNaN(v) ? "–" : Number(v).toFixed(d);
const KIND_VI = {spc_batch: "SPC lô", spc_shift: "SPC ca (u-chart)", western_electric: "Western Electric", shift_cluster: "Cụm theo ca", location_cluster: "Cụm vị trí", vibration: "Rung động", incident: "Sự cố"};
const GRID_VI = ["trên-trái", "trên-giữa", "trên-phải", "giữa-trái", "chính giữa", "giữa-phải", "dưới-trái", "dưới-giữa", "dưới-phải"];
const skel = n => `<div class="card">${'<div class="skel line"></div>'.repeat(n)}</div>`;
const errBox = (el, e) => el.innerHTML = `<div class="card"><p class="err">${esc(e.message || e)}</p></div>`;

// stream SSE vào một phần tử (dùng cho giải thích phương án)
async function streamInto(path, box, opts = {method: "POST"}) {
  box.innerHTML = `<pre class="expl"><span class="typing"><i></i><i></i><i></i></span></pre>`;
  const pre = $("pre", box); let typer = null, meta = null;
  await sseFetch(path, opts, ev => {
    if (ev.type === "meta") meta = ev;
    else if (ev.type === "delta" || ev.type === "whole") {
      if (!typer) { pre.innerHTML = ""; typer = new M.Typer(pre, {perFrame: 2}); }
      let t = ev.text; if (ev.type === "whole") { try { const j = JSON.parse(ev.data); t = j.text || j.explanation || ev.data; } catch { t = ev.data; } }
      typer.push(t || "");
    } else if (ev.type === "error") M.toast("Trợ lý AI lỗi", ev.message || "", "warn");
  });
  if (typer) { typer.end(); await typer.finished; } else pre.textContent = "(không có nội dung)";
  if (meta) box.prepend(h(`<div class="meta">Nguồn: ${meta.llm ? "Trợ lý AI CellGuard" : "theo luật"} · LLM chỉ giải thích, không đổi số</div>`));
}

/* ---------- badge cảnh báo trên thanh điều hướng ---------- */
let seenAlerts = +sessionStorage.getItem("qc_seen_alerts") || 0;
async function refreshAlerts() {
  try {
    const a = await api("/api/alerts"); const n = a.counts?.total ?? (a.alerts || []).length;
    QC.setPill("alerts", n, n > seenAlerts);
    const m = await api("/api/maintenance"); QC.setPill("maint", (m.machines || []).filter(x => x.status !== "OK").length, true);
    planBadge();
  } catch {}
}
async function planBadge() { try { const p = await api("/api/plan"); QC.setPill("plan", p.filter(x => x.status === "PROPOSED").length, true); } catch {} }
window.QCOps = {refreshAlerts, planBadge};

/* ================= SPC & cảnh báo ================= */
page("alerts", {title: "SPC & cảnh báo", icon: "⚠", sec: "Phân tích", lead: true, render(el) {
  el.innerHTML = `<div id="aList">${skel(4)}</div>
    <div class="grid2"><div class="card"><h3>p-chart theo lô <small>vi phạm Western Electric tô đỏ</small></h3><div class="chart-box"><canvas id="pC"></canvas></div><div id="pV" class="meta"></div></div>
      <div class="card"><h3>u-chart lỗi/sản phẩm theo ca</h3><div class="chart-box"><canvas id="uC"></canvas></div><div id="uV" class="meta"></div></div></div>
    <div class="grid2"><div class="card"><h3>Cụm lỗi theo vị trí (lưới 3×3) <small>binomial, p &lt; 0.01 và ≥ 5 lỗi</small></h3><div id="heat"></div></div>
      <div class="card"><h3>Cụm lỗi theo ca <small>&gt; TB + 2σ các ca trước</small></h3><div id="shiftC"></div></div></div>`;
  (async () => {
    const [a, spc] = await Promise.all([api("/api/alerts"), api("/api/analytics/spc")]);
    const al = a.alerts || []; seenAlerts = al.length; sessionStorage.setItem("qc_seen_alerts", seenAlerts); QC.setPill("alerts", al.length, false);
    const list = $("#aList", el);
    list.innerHTML = `<div class="kpis"><div class="kpi ${al.length ? "red" : "green"}"><span>Tổng cảnh báo</span><b data-count="${al.length}">0</b></div>
      <div class="kpi red ${a.counts?.critical ? "pulse-red" : ""}"><span>Nghiêm trọng</span><b data-count="${a.counts?.critical || 0}">0</b></div>
      ${Object.entries(al.reduce((m, x) => (m[x.kind] = (m[x.kind] || 0) + 1, m), {})).map(([k, n]) => `<div class="kpi amber"><span>${esc(KIND_VI[k] || k)}</span><b data-count="${n}">0</b></div>`).join("")}</div>
      <div class="card"><h3>Cảnh báo hiện tại <small>do code tính (SPC, binomial, FFT) – không do LLM</small></h3>
      ${al.length ? `<div class="tbl-wrap"><table><tr><th>Mức</th><th>Loại</th><th>Đối tượng</th><th class="num">Giá trị</th><th class="num">Ngưỡng</th><th>Luật</th><th>Nội dung</th><th>Lúc</th><th></th></tr>
        ${al.map(x => `<tr class="${x.severity === "critical" ? "alert" : ""}"><td>${badge(x.severity === "critical" ? "critical" : "warn")}</td><td>${esc(KIND_VI[x.kind] || x.kind)}</td><td><b>${esc(x.target)}</b></td>
          <td class="num">${fx(x.value, 3)}</td><td class="num">${fx(x.limit, 3)}</td><td style="white-space:normal;min-width:200px;max-width:340px">${esc(x.rule)}</td><td style="white-space:normal;min-width:220px">${esc(x.message)}</td><td>${esc(fmtTime(x.at))}</td>
          <td>${/^(spc_batch|western_electric|incident)$/.test(x.kind) ? `<button class="btn sm" data-tr="${esc(x.target)}">Truy vết →</button>` : x.kind === "vibration" ? `<button class="btn sm" data-mt>Bảo trì →</button>` : ""}</td></tr>`).join("")}</table></div>`
      : `<div class="empty"><span class="ei">✓</span><b>Chưa có cảnh báo nào.</b><br>Khi tỉ lệ lỗi của một lô hoặc ca vượt mức bình thường, cảnh báo sẽ hiện ở đây.</div>`}</div>`;
    M.countAll(list); M.stagger($(".kpis", list)); $("table", list) && M.stagger($("tbody", list) || $("table", list));
    $$("[data-tr]", list).forEach(b => b.onclick = () => { sessionStorage.setItem("qc_trace", b.dataset.tr); QC.open("trace"); });
    $$("[data-mt]", list).forEach(b => b.onclick = () => QC.open("maint"));
    // p-chart
    const P = spc.p_chart?.points || [], vio = new Set((spc.p_chart?.violations || []).map(v => v.index));
    mkChart($("#pC", el), {type: "line", data: {labels: P.map(p => p.batch_id), datasets: [
      {label: "p", data: P.map(p => p.p * 100), borderColor: CV("accent"), tension: 0, pointRadius: P.map((p, i) => p.out || vio.has(i) ? 7 : 4), pointBackgroundColor: P.map((p, i) => p.out || vio.has(i) ? CV("fail") : CV("accent"))},
      {label: "UCL", data: P.map(p => p.ucl * 100), borderColor: CV("fail"), borderDash: [6, 4], pointRadius: 0, stepped: "middle"},
      {label: "LCL", data: P.map(p => p.lcl * 100), borderColor: CV("review"), borderDash: [6, 4], pointRadius: 0, stepped: "middle"},
      {label: "p̄", data: P.map(() => (spc.p_chart?.pbar || 0) * 100), borderColor: CV("c2"), borderDash: [2, 3], pointRadius: 0}]},
      options: {scales: {y: {beginAtZero: true, ticks: {callback: v => v + "%"}}}}});
    $("#pV", el).innerHTML = (spc.p_chart?.violations || []).map(v => `<span class="badge b-alarm">${esc(v.batch_id)}: ${esc(v.rule)}</span>`).join(" ") || "Không vi phạm.";
    const U = spc.u_chart?.points || [];
    mkChart($("#uC", el), {type: "line", data: {labels: U.map(p => p.label), datasets: [
      {label: "u (lỗi/SP)", data: U.map(p => p.u), borderColor: CV("c3"), backgroundColor: "rgba(129,140,248,.15)", fill: true, tension: 0, pointRadius: U.map(p => p.out ? 7 : 3), pointBackgroundColor: U.map(p => p.out ? CV("fail") : CV("c3"))},
      {label: "UCL", data: U.map(p => p.ucl), borderColor: CV("fail"), borderDash: [6, 4], pointRadius: 0, stepped: "middle"},
      {label: "ū", data: U.map(() => spc.u_chart?.ubar), borderColor: CV("c2"), borderDash: [2, 3], pointRadius: 0}]}});
    $("#uV", el).innerHTML = (spc.u_chart?.violations || []).map(v => `<span class="badge b-alarm">${esc(v.label || v.index)}: ${esc(v.rule)}</span>`).join(" ") || "Không vi phạm.";
    // heatmap 3x3
    const cells = spc.location?.cells || [], mx = Math.max(1, ...cells.map(c => c.count));
    $("#heat", el).innerHTML = `<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;max-width:420px;aspect-ratio:4/3;margin:auto">
      ${[...Array(9)].map((_, i) => { const c = cells.find(x => x.cell === i) || {count: 0}; const k = c.count / mx;
        return `<div class="pop ${c.flag ? "pulse-red" : ""}" style="animation-delay:${i * 60}ms;border-radius:10px;display:grid;place-items:center;text-align:center;background:rgba(${c.flag ? "239,68,68" : "34,211,238"},${.08 + k * .55});border:1px solid ${c.flag ? "#ef4444" : "var(--line2)"}">
          <div><b style="font-size:20px">${c.count}</b><div class="meta">${GRID_VI[i]}</div><div class="meta mono">p=${c.p_value != null ? Number(c.p_value).toExponential(1) : "–"}</div></div></div>`; }).join("")}</div>
      <p class="meta" style="text-align:center">${spc.location?.n_defects ?? 0} lỗi trên ${spc.location?.n_items ?? 0} sản phẩm gần nhất. Ô viền đỏ: lỗi lặp lại cùng vị trí (nghi khuôn/đồ gá).</p>`;
    const sc = spc.shift_cluster || [];
    $("#shiftC", el).innerHTML = sc.length ? `<div class="tbl-wrap"><table><tr><th>Ngày</th><th>Ca</th><th class="num">SP</th><th class="num">Lỗi/SP</th><th class="num">Ngưỡng</th><th></th></tr>
      ${sc.map(x => `<tr class="${x.alert || x.flag ? "alert" : ""}"><td>${esc(x.day || "")}</td><td>${esc(x.shift || x.label || "")}</td><td class="num">${x.total ?? x.n ?? ""}</td><td class="num">${fx(x.density ?? x.u ?? (x.n_defects / Math.max(1, x.total)), 2)}</td><td class="num">${fx(x.limit ?? x.threshold, 2)}</td><td>${x.alert || x.flag ? '<span class="badge b-alarm">bất thường</span>' : ""}</td></tr>`).join("")}</table></div>`
      : `<div class="empty">Chưa đủ dữ liệu theo ca. Cần kiểm tra thêm ảnh trong vài ca để so sánh.</div>`;
  })().catch(e => errBox($("#aList", el), e));
  return killCharts;
}});

/* ================= Bảo trì FFT ================= */
page("maint", {title: "Bảo trì FFT", icon: "∿", sec: "Phân tích", lead: true, render(el) {
  el.innerHTML = `<div class="banner ok" style="margin:0 0 14px">RMS, kurtosis, phổ FFT và giới hạn 3σ do code tính từ giai đoạn baseline của từng máy.</div>
    <div class="grid3" id="mCards">${skel(3)}${skel(3)}${skel(3)}</div>
    <div class="grid2" id="mCharts" hidden><div class="card"><h3>Phổ FFT mới nhất <small id="mName"></small></h3><div class="chart-box"><canvas id="fft"></canvas></div></div>
      <div class="card"><h3>Xu hướng RMS &amp; năng lượng dải lỗi</h3><div class="chart-box"><canvas id="rms"></canvas></div></div></div>`;
  let charts = [];
  (async () => {
    const d = await api("/api/maintenance"); const ms = d.machines || [];
    const cards = $("#mCards", el);
    cards.innerHTML = ms.map((m, i) => `<div class="card" data-i="${i}" style="cursor:pointer;margin:0;${m.status !== "OK" ? "border-color:" + (m.status === "MAINTENANCE" ? "var(--fail)" : "var(--review)") : ""}" ${m.status === "MAINTENANCE" ? 'class="card pulse-red"' : ""}>
      <div class="row" style="align-items:center"><h3 style="margin:0">${esc(m.machine)}</h3><span class="meta">${esc(m.station)}</span><div class="grow"></div>${badge(m.status === "OK" ? "ok" : m.status === "WARNING" ? "warn" : "alarm").replace(/>[^<]+</, `>${m.status === "OK" ? "Bình thường" : m.status === "WARNING" ? "Theo dõi" : "Cần bảo trì"}<`)}</div>
      <div class="kpis" style="margin:12px 0 0;grid-template-columns:1fr 1fr"><div class="kpi"><span>RMS (UCL ${fx(m.ucl_rms, 3)})</span><b data-count="${m.rms_latest}" data-dec="3">0</b></div>
        <div class="kpi"><span>Đỉnh phổ</span><b data-count="${m.peak_freq_hz}" data-dec="1" data-suffix=" Hz">0</b></div></div>
      ${(m.reasons || []).length ? `<ul class="meta" style="margin:8px 0 0;padding-left:18px">${m.reasons.map(r => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}</div>`).join("") || `<div class="empty">Chưa có dữ liệu rung từ máy nào. Khi cảm biến gửi dữ liệu, tình trạng từng máy sẽ hiện ở đây.</div>`;
    M.stagger(cards); M.countAll(cards);
    const show = i => {
      const m = ms[i]; if (!m) return; $$("[data-i]", cards).forEach(c => c.style.outline = c.dataset.i == i ? "2px solid var(--accent)" : "");
      $("#mCharts", el).hidden = false; $("#mName", el).textContent = `${m.machine} · tần số lỗi ${fx(m.fault_freq_hz, 0)} Hz`;
      charts.forEach(c => c.destroy()); charts = [];
      const f = m.spectrum?.freq || [], A = m.spectrum?.amp || [];
      charts.push(mkChart($("#fft", el), {type: "line", data: {labels: f.map(x => Math.round(x)), datasets: [
        {label: "Biên độ", data: A, borderColor: CV("accent"), backgroundColor: "rgba(34,211,238,.12)", fill: true, pointRadius: f.map(x => Math.abs(x - m.fault_freq_hz) < 1.5 ? 6 : 0), pointBackgroundColor: CV("fail"), borderWidth: 1.5, tension: 0}]},
        options: {plugins: {legend: {display: false}, tooltip: {callbacks: {title: t => t[0].label + " Hz"}}}, scales: {x: {ticks: {maxTicksLimit: 12, callback(v) { return this.getLabelForValue(v) + " Hz"; }}}}}}));
      const tr = m.rms_trend || [];
      charts.push(mkChart($("#rms", el), {type: "line", data: {labels: tr.map(x => fmtTime(x.t).slice(5)), datasets: [
        {label: "RMS", data: tr.map(x => x.rms), borderColor: CV("c3"), tension: .25, pointRadius: tr.map(x => x.rms > m.ucl_rms ? 6 : 2), pointBackgroundColor: tr.map(x => x.rms > m.ucl_rms ? CV("fail") : CV("c3"))},
        {label: "UCL RMS", data: tr.map(() => m.ucl_rms), borderColor: CV("fail"), borderDash: [6, 4], pointRadius: 0},
        {label: "Năng lượng dải lỗi", data: tr.map(x => x.band), borderColor: CV("review"), tension: .25, pointRadius: 0, yAxisID: "y1"},
        {label: "UCL dải", data: tr.map(() => m.ucl_band), borderColor: CV("review"), borderDash: [2, 4], pointRadius: 0, yAxisID: "y1"}]},
        options: {scales: {y: {position: "left"}, y1: {position: "right", grid: {drawOnChartArea: false}}}}}));
    };
    $$("[data-i]", cards).forEach(c => c.onclick = () => show(+c.dataset.i));
    const worst = Math.max(0, ms.findIndex(m => m.status === "MAINTENANCE"));
    show(worst >= 0 ? worst : 0);
  })().catch(e => errBox($("#mCards", el), e));
  return () => { charts.forEach(c => c?.destroy()); killCharts(); };
}});

/* ================= Truy vết & RCA ================= */
page("trace", {title: "Truy vết lô & RCA", icon: "⌥", sec: "Phân tích", lead: true, render(el) {
  el.innerHTML = `<div class="card row"><label class="lbl grow">Lô thành phẩm<select id="tB"></select></label>
    <button class="btn" id="tGo"><span>Truy vết</span></button><button class="btn primary" id="rGo"><span>Phân tích nguyên nhân (RCA)</span></button>
    <button class="btn" id="saGo" title="Chạy chuỗi Inspection → Analytics → Trace/RCA → Planning cho lô này"><span>Chạy đa tác tử</span></button></div>
    <div id="tOut"></div><div id="rOut"></div>
    <details class="card"><summary><b>Tài liệu SOP / FMEA</b> <span class="meta">(RPN = S×O×D do code tính)</span></summary><div id="docs" style="margin-top:12px"></div></details>`;
  const sel = $("#tB", el);
  const trace = async () => {
    const b = sel.value; if (!b) return; sessionStorage.setItem("qc_trace", b);
    const out = $("#tOut", el); out.innerHTML = skel(5); $("#rOut", el).innerHTML = "";
    try {
      const t = await api("/api/trace/" + encodeURIComponent(b));
      const mats = t.materials || [], sus = t.suspect?.lot_id;
      let li = 0;
      const sub = (title, rows) => rows?.length ? `<div class="card" style="margin:0"><h3>${title}</h3><div class="tbl-wrap"><table>${rows.map(r => `<tr><td>${esc(r.name || r.machine || r.station || r.shift || r.id || "")}</td><td class="num">${r.n ?? ""}</td><td class="num">${pct(r.fail_rate)}</td><td class="num mono">${r.p_value != null ? "p=" + Number(r.p_value).toExponential(1) : ""}</td></tr>`).join("")}</table></div></div>` : "";
      out.innerHTML = `<div class="card"><h3>Cây phả hệ lô ${esc(b)} <small>tỉ lệ lỗi và kiểm định Fisher do code tính</small></h3>
        ${sus ? `<div class="banner" style="margin:0 0 12px">Nghi vấn hàng đầu: lô vật tư <b>${esc(sus)}</b> (p = ${Number(t.suspect.p_value).toExponential(2)}). Đây là kết quả thống kê, cần QC xác nhận.</div>` : ""}
        <div class="tree"><ul><li style="--i:${li++}"><span class="node"><b>${esc(b)}</b><span class="rate">${pct(t.fail_rate)} lỗi</span><span class="meta">${t.n ?? ""} SP</span></span>
          <ul>${mats.map(m => `<li style="--i:${li++}"><span class="node ${m.lot_id === sus ? "sus" : ""}">#${m.rank ?? ""} <b>${esc(m.lot_id)}</b><span class="meta">${esc(m.type)} · ${esc(m.supplier || "")}</span>
              <span class="rate">dùng: ${pct(m.with?.n ? m.with.fail / m.with.n : null)} · không dùng: ${pct(m.without?.n ? m.without.fail / m.without.n : null)}</span><span class="mono meta">p=${m.p_value != null ? Number(m.p_value).toExponential(1) : "–"}</span>${m.quarantined ? badge("HOLD").replace("GIỮ LẠI", "cách ly") : ""}</span>
            <ul>${(m.batches || []).map(x => `<li style="--i:${li++}"><span class="node ${x.batch_id === b ? "" : ""}"><span>${esc(x.batch_id)}</span><span class="rate" style="color:${x.fail_rate > (t.fail_rate || 0) * .8 && x.fail_rate > .1 ? "#f87171" : "inherit"}">${pct(x.fail_rate)}</span><span class="meta">${x.n} SP</span></span></li>`).join("")}</ul></li>`).join("")}</ul></li></ul></div></div>
        <div class="grid3">${sub("Máy", t.machines)}${sub("Trạm", t.stations)}${sub("Ca", t.shifts)}</div>`;
    } catch (e) { errBox(out, e); }
  };
  const rca = async () => {
    const b = sel.value; const btn = $("#rGo", el); M.busy(btn, true, "Đang gom bằng chứng…");
    const out = $("#rOut", el); out.innerHTML = skel(6);
    try {
      const r = await api("/api/rca/" + encodeURIComponent(b), {method: "POST"});
      const ish = r.ishikawa || {}, VI = {Man: "Con người", Machine: "Máy móc", Method: "Phương pháp", Material: "Vật liệu", Measurement: "Đo lường", Environment: "Môi trường"};
      out.innerHTML = `<div class="card"><h3>Phân tích nguyên nhân gốc rễ – lô ${esc(b)} <small>nguồn: ${String(r.source).startsWith("gemini") ? "Trợ lý AI CellGuard" : "mẫu FMEA theo luật"} · tin cậy: ${esc(r.confidence || "–")}</small></h3>
        <div class="banner" style="margin:0 0 12px">${esc(r.note || "Giả thuyết, cần QC xác nhận")}</div>
        <h4 style="margin:6px 0">Ishikawa 6M</h4><div class="fishbone stagger">${Object.keys(VI).map((k, i) => `<div class="bone" style="--i:${i}"><h4>${VI[k]} <span class="meta">(${k})</span></h4>
          <ul><li class="ty" data-t="${esc(ish[k]?.hypothesis || "–")}"></li>${ish[k]?.evidence ? `<li class="meta">Bằng chứng: ${esc(typeof ish[k].evidence === "string" ? ish[k].evidence : JSON.stringify(ish[k].evidence))}</li>` : ""}</ul></div>`).join("")}</div>
        <div class="grid2" style="margin-top:14px"><div><h4 style="margin:6px 0">5-Whys</h4><ol class="whys stagger">${(r.five_whys || []).map((w, i) => `<li style="--i:${i}">${esc(w)}</li>`).join("")}</ol></div>
        <div><h4 style="margin:6px 0">Hành động đề xuất</h4><ul class="stagger">${(r.actions || []).map((a, i) => `<li style="--i:${i}">${esc(a)}</li>`).join("")}</ul>
          <h4 style="margin:10px 0 6px">Trích dẫn SOP/FMEA</h4><div>${(r.citations || []).map(c => `<span class="chip">${esc(c)}</span>`).join(" ") || "–"}</div></div></div>
        <div style="margin-top:10px"><button class="btn" id="rAsk"><span>Hỏi Trợ lý AI (tự gọi công cụ) về lô này</span></button></div>
        <details style="margin-top:10px"><summary class="meta">Bằng chứng do code gom (gửi cho LLM dưới dạng văn bản, không gửi ảnh)</summary><pre class="expl mono" style="font-size:11.5px">${esc(JSON.stringify(r.evidence || {}, null, 2))}</pre></details></div>`;
      for (const li of $$(".ty", out)) M.typeText(li, li.dataset.t, {perFrame: 3, caret: false});
      const ask = $("#rAsk", out); if (ask) ask.onclick = () => { window.QCChat.open(); window.QCChat.ask(`Phân tích lô ${b}: tỉ lệ lỗi, truy vết lô vật tư nghi vấn, máy/ca liên quan và đề xuất xử lý theo SOP.`); };
      out.scrollIntoView({behavior: "smooth", block: "start"});
    } catch (e) { errBox(out, e); }
    M.busy(btn, false, "Phân tích nguyên nhân (RCA)");
  };
  $("#tGo", el).onclick = trace; $("#rGo", el).onclick = rca; sel.onchange = trace;
  $("#saGo", el).onclick = async e => {
    const btn = e.currentTarget; M.busy(btn, true, "Đang chạy…");
    try { const r = await api("/api/agent/supervisor/run", {json: {batch_id: sel.value}}); M.toast("Đa tác tử chạy xong", (r.steps || []).map(s => s.agent).join(" → ") + (r.plan_id ? ` · phương án #${r.plan_id}` : ""), "ok", 6000); planBadge(); }
    catch (ex) { M.toast("Lỗi chạy đa tác tử", ex.message, "err"); }
    M.busy(btn, false, "Chạy đa tác tử");
  };
  (async () => {
    const st = await api("/api/stats/batches"); const B = (st.batches || []).slice().sort((a, b) => (b.alert - a.alert) || (b.defect_rate ?? b.fail_rate) - (a.defect_rate ?? a.fail_rate));
    sel.innerHTML = B.map(s => `<option value="${esc(s.batch_id)}">${esc(s.batch_id)} · ${pct(s.defect_rate ?? s.fail_rate)} lỗi${s.alert ? " · ⚠ vượt UCL" : ""}</option>`).join("");
    const want = sessionStorage.getItem("qc_trace"); if (want && B.some(s => s.batch_id === want)) sel.value = want;
    if (sel.value) trace(); else $("#tOut", el).innerHTML = `<div class="empty"><b>Chưa có lô nào để truy vết.</b><br>Hãy kiểm tra ảnh trước; lô nào có nhiều lỗi sẽ chọn được ở đây.</div>`;
  })().catch(e => errBox($("#tOut", el), e));
  $("details", el).addEventListener("toggle", async ev => {
    const box = $("#docs", el); if (!ev.target.open || box.dataset.ok) return; box.dataset.ok = 1; box.innerHTML = skel(3);
    try {
      const [sop, fm] = await Promise.all([api("/api/docs/sop"), api("/api/docs/fmea")]);
      box.innerHTML = `<div class="grid2"><div>${(sop.sections || []).map(s => `<details><summary><b>${esc(s.id)}</b> ${esc(s.title)}</summary><pre class="expl">${esc(s.text)}</pre></details>`).join("")}</div>
        <div class="tbl-wrap"><table><tr><th>Hạng mục</th><th>Failure mode</th><th>Nguyên nhân</th><th class="num">S</th><th class="num">O</th><th class="num">D</th><th class="num">RPN</th><th>Hành động</th></tr>
        ${(fm.rows || []).map(r => `<tr class="${r.RPN >= 150 ? "alert" : ""}"><td>${esc(r.item)}</td><td>${esc(r.failure_mode)}</td><td style="white-space:normal">${esc(r.cause)}</td><td class="num">${r.S}</td><td class="num">${r.O}</td><td class="num">${r.D}</td><td class="num"><b>${r.RPN}</b></td><td style="white-space:normal">${esc(r.action)}</td></tr>`).join("")}</table></div></div>`;
    } catch (e) { errBox(box, e); }
  });
}});

/* ================= Lập lịch OR-Tools ================= */
const PRI_C = ["#38bdf8", "#22d3ee", "#a78bfa", "#f472b6", "#fbbf24"];
function gantt(plan, data) {
  const A = plan.assignments || [], lines = [...new Set([...(data?.lines || []).map(l => l.line), ...A.map(a => a.line)])].sort();
  const H = Math.max(72, ...A.map(a => a.end_h || 0), ...A.map(a => a.due_h || 0)), x = v => (v / H * 100).toFixed(2) + "%";
  const maint = l => [...((data?.lines || []).find(z => z.line === l)?.maintenance || []), ...((plan.constraints?.line_downtime || []).filter(d => d.line === l))];
  let i = 0;
  return `<div class="gantt">${lines.map(l => `<div class="g-row"><b>${esc(l)}</b><div class="g-lane">
      ${maint(l).map(m => `<div class="g-bar maint" style="--i:${i++};left:${x(m.start_h)};width:${x(m.end_h - m.start_h)}" title="Bảo trì / dừng ${m.start_h}–${m.end_h}h">bảo trì</div>`).join("")}
      ${A.filter(a => a.line === l).map(a => `<div class="g-bar ${a.late_h > 0 ? "late" : ""}" style="--i:${i++};left:${x(a.start_h)};width:${x(a.end_h - a.start_h)};background:${PRI_C[(a.priority || 1) - 1] || PRI_C[0]}"
        title="${esc(a.order)} · ${fx(a.start_h, 1)}–${fx(a.end_h, 1)}h · hạn ${a.due_h}h${a.late_h > 0 ? " · trễ " + fx(a.late_h, 1) + "h" : ""}">${esc(a.order)}${a.late_h > 0 ? " ⏰" : ""}</div>`).join("")}
    </div></div>`).join("")}
    <div class="g-axis">${[...Array(Math.floor(H / 12) + 1)].map((_, k) => `<span style="left:${x(k * 12)}">${k * 12}h</span>`).join("")}</div></div>
    <p class="meta">Màu theo mức ưu tiên · viền đỏ ⏰ = trễ hạn · sọc xám = khung bảo trì / dừng chuyền.</p>`;
}
function kpiRow(c) {
  if (!c) return "";
  const b = c.before || {}, a = c.after || {};
  const row = (lbl, k, d = 1) => { const dv = (a[k] ?? 0) - (b[k] ?? 0); return `<tr><td>${lbl}</td><td class="num">${fx(b[k], d)}</td><td class="num"><b>${fx(a[k], d)}</b></td><td class="num" style="color:${dv > 0 ? "#f87171" : dv < 0 ? "#4ade80" : "inherit"}">${dv > 0 ? "+" : ""}${fx(dv, d)}</td></tr>`; };
  return `<div class="tbl-wrap"><table><tr><th>Chỉ số (code tính)</th><th class="num">Trước</th><th class="num">Sau</th><th class="num">Δ</th></tr>
    ${row("Trễ hạn có trọng số", "weighted_tardiness")}${row("Tổng giờ trễ", "total_tardiness_h")}${row("Makespan (h)", "makespan_h")}
    <tr><td>Đơn trễ</td><td class="num">${esc((b.late_orders || []).join(", ") || "–")}</td><td class="num">${esc((a.late_orders || []).join(", ") || "–")}</td><td></td></tr></table></div>
    ${(c.changed_orders || []).length ? `<p class="meta">Đơn bị ảnh hưởng: ${c.changed_orders.map(esc).join(", ")}</p>` : ""}`;
}
page("plan", {title: "Lập lịch OR-Tools", icon: "▦", sec: "Điều phối", lead: true, render(el) {
  el.innerHTML = `<div class="grid2">
    <form class="card" id="rpF"><h3>Ràng buộc phát sinh <small>Trợ lý AI dịch sang JSON → code kiểm tra → CP-SAT giải</small></h3>
      <textarea id="rpT" rows="3" placeholder="VD: Chuyền L2 bảo trì từ 0h đến 6h, ưu tiên đơn ORD-05, cách ly lô AL-2412-03"></textarea>
      <details style="margin-top:8px"><summary class="meta">Nhập tay (không cần Trợ lý AI)</summary>
        <div class="row" style="margin-top:8px"><label class="lbl">Chuyền dừng<input id="mL" placeholder="L2" style="width:80px"></label><label class="lbl">Từ (h)<input id="mS" type="number" min="0" style="width:80px"></label><label class="lbl">Đến (h)<input id="mE" type="number" min="0" style="width:80px"></label></div>
        <div class="row" style="margin-top:8px"><label class="lbl grow">Đơn ưu tiên (phẩy)<input id="mP" placeholder="ORD-05"></label><label class="lbl grow">Cách ly lô vật tư (phẩy)<input id="mQ" placeholder="AL-2412-03"></label></div></details>
      <div class="row" style="margin-top:12px"><button class="btn primary" id="rpB"><span>Giải lại lịch</span></button><span class="meta" id="rpM"></span></div></form>
    <div class="card"><h3>Tồn kho BOM <small>nhu cầu = định mức × SL; khả dụng = tồn − cách ly − giữ chỗ</small></h3><div id="bom">${'<div class="skel line"></div>'.repeat(4)}</div></div></div>
    <div id="planView"></div>
    <div class="card"><h3>Lịch sử phương án</h3><div id="pList">${'<div class="skel line"></div>'.repeat(3)}</div></div>`;
  let DATA = null;
  const bomHtml = bc => `<div class="tbl-wrap"><table><tr><th>Vật tư</th><th class="num">Cần</th><th class="num">Khả dụng</th><th style="width:35%"></th><th class="num">Thiếu</th></tr>
    ${(bc?.rows || []).map(r => `<tr class="${r.shortage > 0 ? "alert" : ""}"><td>${esc(r.type)}</td><td class="num">${fx(r.need, 1)}</td><td class="num">${fx(r.available, 1)}</td>
      <td><div class="progress"><i style="background:${r.shortage > 0 ? "var(--fail)" : ""}" data-w="${Math.min(100, r.need / Math.max(1e-9, r.available) * 100)}"></i></div></td><td class="num">${r.shortage > 0 ? `<b style="color:#f87171">${fx(r.shortage, 1)}</b>` : "0"}</td></tr>`).join("")}</table></div>
    <p class="meta">${bc?.ok ? "✓ Đủ vật tư cho toàn bộ đơn." : "⚠ Thiếu vật tư: solver sẽ báo INFEASIBLE hoặc dời đơn."}</p>`;
  const growBars = box => requestAnimationFrame(() => setTimeout(() => $$(".progress i[data-w]", box).forEach(b => { b.style.setProperty("--w", b.dataset.w / 100); }), 50));
  const showPlan = async id => {
    const v = $("#planView", el); v.innerHTML = skel(6);
    try {
      const p = await api("/api/plan/" + id);
      v.innerHTML = `<div class="card"><div class="row" style="align-items:center"><h3 style="margin:0">Phương án #${p.id}</h3>${badge(p.status)} ${badge(p.solver_status)}
          <span class="meta">${esc(p.created_by)} · ${esc(fmtTime(p.created_at))} · ${esc(p.trigger || "")}${p.parsed_by ? " · ràng buộc dịch bởi " + esc(p.parsed_by) : ""}</span><div class="grow"></div>
          ${p.status === "PROPOSED" ? `<button class="btn pass" id="apB"><span>✓ Duyệt áp dụng</span></button><button class="btn fail" id="rjB"><span>✕ Từ chối</span></button>` : ""}</div>
        ${(p.validation_errors || []).length ? `<div class="banner" style="margin:10px 0 0">Ràng buộc bị loại khi kiểm tra: ${p.validation_errors.map(esc).join("; ")}</div>` : ""}
        ${(p.deferred || []).length ? `<div class="banner" style="margin:10px 0 0">Đơn bị hoãn do thiếu vật tư (phương án dự phòng): <b>${p.deferred.map(esc).join(", ")}</b>${p.fallback_status ? " · solver dự phòng: " + esc(p.fallback_status) : ""}</div>` : ""}
        ${(p.infeasible_reasons || []).length ? `<div class="banner" style="margin:10px 0 0;color:#fca5a5;border-color:#ef4444">Không khả thi: ${p.infeasible_reasons.map(esc).join("; ")}</div>` : ""}
        ${p.constraints ? `<p class="meta mono" style="margin:10px 0">Ràng buộc: ${esc(JSON.stringify(p.constraints))}</p>` : ""}
        ${gantt(p, p.lines ? {lines: p.lines} : DATA)}
        <div class="grid2" style="margin-top:14px"><div><h4 style="margin:0 0 8px">So sánh trước / sau</h4>${kpiRow(p.compare)}</div>
          <div><h4 style="margin:0 0 8px">Giải thích đánh đổi <button class="btn sm" id="exB" style="margin-left:8px"><span>✨ Giải thích</span></button></h4>
            <div id="exO">${p.explanation ? `<pre class="expl">${esc(p.explanation)}</pre>` : '<p class="hint">Bấm "Giải thích" để trợ lý viết (LLM không đổi số).</p>'}</div></div></div>
        ${p.bom_check ? `<details style="margin-top:10px"><summary class="meta">Kiểm tra BOM của phương án</summary>${bomHtml(p.bom_check)}</details>` : ""}</div>`;
      $$("details", v).forEach(d => d.addEventListener("toggle", () => growBars(d)));
      $("#exB", v).onclick = async e => { const b = e.currentTarget; M.busy(b, true); try { await streamInto(`/api/plan/${p.id}/explain`, $("#exO", v)); } catch (ex) { M.toast("Không giải thích được", ex.message, "err"); } M.busy(b, false, "✨ Giải thích lại"); };
      const act = async (kind, btn) => { M.busy(btn, true); try { await api(`/api/plan/${p.id}/${kind}`, {json: {note: ""}}); M.toast(kind === "approve" ? "Đã duyệt phương án #" + p.id : "Đã từ chối phương án #" + p.id, "Đã ghi vào nhật ký kiểm toán.", kind === "approve" ? "ok" : "warn"); showPlan(p.id); loadList(); planBadge(); } catch (ex) { M.toast("Lỗi", ex.message, "err"); M.busy(btn, false); } };
      $("#apB", v) && ($("#apB", v).onclick = e => act("approve", e.currentTarget)); $("#rjB", v) && ($("#rjB", v).onclick = e => act("reject", e.currentTarget));
    } catch (e) { errBox(v, e); }
  };
  const loadList = async () => {
    const ps = await api("/api/plan"); const box = $("#pList", el);
    box.innerHTML = ps.length ? `<div class="tbl-wrap"><table><tr><th>#</th><th>Trạng thái</th><th>Solver</th><th>Tạo bởi</th><th>Lý do</th><th class="num">Trễ có trọng số</th><th>Lúc</th><th></th></tr>
      ${ps.map(p => `<tr><td>${p.id}</td><td>${badge(p.status)}</td><td>${badge(p.solver_status)}</td><td>${esc(p.created_by)}</td><td style="white-space:normal">${esc(p.trigger || "")}</td><td class="num">${fx(p.kpi?.weighted_tardiness, 1)}</td><td>${esc(fmtTime(p.created_at))}</td><td><button class="btn sm" data-p="${p.id}">Xem</button></td></tr>`).join("")}</table></div>`
      : `<div class="empty">Chưa có phương án. Nhập ràng buộc và bấm "Giải lại lịch".</div>`;
    $$("[data-p]", box).forEach(b => b.onclick = () => { showPlan(b.dataset.p); $("#planView", el).scrollIntoView({behavior: "smooth"}); });
    return ps;
  };
  $("#rpF", el).onsubmit = async e => {
    e.preventDefault(); const btn = $("#rpB", el); M.busy(btn, true, "CP-SAT đang giải…"); $("#rpM", el).textContent = "";
    const body = {}, t = $("#rpT", el).value.trim(); if (t) body.text = t;
    const c = {}, L = $("#mL", el).value.trim();
    if (L) c.line_downtime = [{line: L, start_h: +$("#mS", el).value || 0, end_h: +$("#mE", el).value || 0}];
    const sp = v => v.split(/[,;\s]+/).map(x => x.trim()).filter(Boolean);
    if ($("#mP", el).value.trim()) c.priority_orders = sp($("#mP", el).value); if ($("#mQ", el).value.trim()) c.quarantine_lots = sp($("#mQ", el).value);
    if (Object.keys(c).length) body.constraints = c;
    try {
      const p = await api("/api/plan/replan", {json: body});
      M.toast(`Phương án #${p.id}: ${p.solver_status}`, `Ràng buộc dịch bởi ${p.parsed_by || "?"}. Chờ bạn duyệt.`, p.solver_status === "INFEASIBLE" ? "err" : "ok", 6000);
      await loadList(); showPlan(p.id); planBadge();
    } catch (ex) { $("#rpM", el).textContent = ex.message; M.toast("Không giải được", ex.message, "err"); }
    M.busy(btn, false, "Giải lại lịch");
  };
  (async () => {
    DATA = await api("/api/plan/data").catch(e => { $("#bom", el).innerHTML = `<p class="err">${esc(e.message)}</p>`; return null; });
    if (DATA) { $("#bom", el).innerHTML = bomHtml(DATA.bom_check) + `<details><summary class="meta">Tồn kho theo lô vật tư (${(DATA.inventory || []).length})</summary><div class="tbl-wrap"><table><tr><th>Lô</th><th>Loại</th><th class="num">Tồn</th><th class="num">Giữ chỗ</th><th>Cách ly</th></tr>
      ${(DATA.inventory || []).map(r => `<tr class="${r.quarantined ? "alert" : ""}"><td>${esc(r.lot_id)}</td><td>${esc(r.type)}</td><td class="num">${fx(r.qty, 0)}</td><td class="num">${fx(r.reserved, 0)}</td><td>${r.quarantined ? "có" : ""}</td></tr>`).join("")}</table></div></details>`; growBars($("#bom", el)); }
    const ps = await loadList();
    const pick = ps.find(p => p.status === "PROPOSED") || ps[0];
    if (pick) showPlan(pick.id);
  })().catch(e => errBox($("#planView", el), e));
}});

/* ================= Đa tác tử ================= */
const AG_VI = {inspection: "Inspection", analytics: "Analytics", trace_rca: "Trace/RCA", planning: "Planning", hitl: "HITL"};
page("agents", {title: "Sự cố & đa tác tử", icon: "⎔", sec: "Điều phối", lead: true, render(el) {
  el.innerHTML = `<div class="card row" style="align-items:center"><div class="grow"><b>Supervisor (LangGraph)</b><div class="meta">Tự chạy khi có cảnh báo mới: Inspection → Analytics → Trace/RCA → Planning → HITL. Không agent nào tự áp dụng phương án.</div></div>
    <button class="btn primary" id="runB"><span>Chạy thủ công</span></button></div><div id="runs">${skel(4)}</div>`;
  const load = async () => {
    const rs = await api("/api/agent/runs?limit=20"); const box = $("#runs", el);
    if (!rs.length) return box.innerHTML = `<div class="empty"><span class="ei">⎔</span><b>Chưa có lượt chạy nào.</b><br>Bấm "Chạy ngay" để các tác tử kiểm tra tình hình hiện tại.</div>`;
    box.innerHTML = rs.map(r => `<div class="card"><div class="row" style="align-items:center"><h3 style="margin:0">Lượt #${r.id}</h3>${badge(r.status === "done" ? "ok" : "alarm").replace(/>[^<]+</, `>${esc(r.status)}<`)}
        <span class="meta">${esc(fmtTime(r.started_at))} · kích hoạt: ${esc(r.trigger)}</span><div class="grow"></div>${r.plan_id ? `<button class="btn sm" data-plan="${r.plan_id}">Phương án #${r.plan_id} →</button>` : ""}</div>
      <div class="timeline stagger" style="margin-top:12px;align-items:stretch">${(r.steps || []).map((s, i) => `${i ? '<span class="tl-arrow" style="align-self:center">→</span>' : ""}
        <div class="tl-node" style="--i:${i};max-width:260px;white-space:normal;padding:8px 10px"><b>${esc(AG_VI[s.agent] || s.agent)}</b> <span class="meta">${fx(s.ms, 0)} ms</span>
          <div class="meta" style="font-family:var(--font)">${esc(s.output || "")}</div></div>`).join("")}</div></div>`).join("");
    M.stagger(box);
    $$("[data-plan]", box).forEach(b => b.onclick = () => QC.open("plan"));
  };
  $("#runB", el).onclick = async e => { const b = e.currentTarget; M.busy(b, true, "Đang chạy…"); try { await api("/api/agent/supervisor/run", {json: {}}); await load(); planBadge(); } catch (ex) { M.toast("Lỗi", ex.message, "err"); } M.busy(b, false, "Chạy thủ công"); };
  load().catch(e => errBox($("#runs", el), e));
  const off = window.QCStream.on(ev => { if (ev.type === "agent_run") load().catch(() => {}); });
  return off;
}});

/* ================= Cài đặt ================= */
page("settings", {title: "Cài đặt", icon: "⚙", sec: "Hệ thống", admin: true, render(el) {
  el.innerHTML = `<div class="grid2">
    <div class="card"><h3>Model phát hiện lỗi</h3><div id="mInfo">${'<div class="skel line"></div>'.repeat(3)}</div>
      <form id="mF" style="margin-top:12px"><label class="drop" style="display:block;padding:18px"><input type="file" name="file" accept=".pt" hidden><b>Chọn best.pt</b> (YOLOv8 detect/segment, ≤ 200 MB)<div class="meta" id="mFn">Nạp thử trước, lỗi thì giữ model cũ. Không cần khởi động lại.</div></label>
        <div class="progress hidden" id="mP" style="margin-top:10px"><i></i></div><div class="row" style="margin-top:10px"><button class="btn primary" id="mB"><span>Tải lên &amp; nạp</span></button><span class="meta" id="mPt"></span></div></form></div>
    <form class="card" id="tF"><h3>Ngưỡng quyết định <small>0 &lt; CONF_MIN &lt; CONF_HIGH &lt; 1</small></h3>
      <div class="row"><label class="lbl">CONF_MIN<input name="CONF_MIN" type="number" step="0.01" min="0.01" max="0.98" style="width:110px"></label>
        <label class="lbl">CONF_HIGH (dưới = mơ hồ → HITL)<input name="CONF_HIGH" type="number" step="0.01" min="0.02" max="0.99" style="width:110px"></label>
        <label class="lbl">AREA_UPGRADE<input name="AREA_UPGRADE" type="number" step="0.005" min="0" max="1" style="width:110px"></label></div>
      <h4 style="margin:14px 0 6px;font-size:13px">Mức nghiêm trọng gốc theo lớp</h4><div class="row" id="sev"></div>
      <div class="row" style="margin-top:14px"><button class="btn primary"><span>Lưu ngưỡng</span></button><span class="meta" id="tM"></span></div></form></div>
  <div class="grid2"><form class="card" id="gF"><h3>Trợ lý AI CellGuard</h3><p class="meta" id="gInfo"></p>
      <div class="row"><label class="lbl">Nhà cung cấp<select name="LLM_PROVIDER"><option value="gemini">API đám mây (Gemini)</option><option value="openai_compat">Model nội bộ / tương thích OpenAI (Ollama, vLLM)</option></select></label></div>
      <p class="meta"><b>Sắp ra mắt:</b> model mở chạy nội bộ, tinh chỉnh bằng dữ liệu riêng của công ty. Chưa triển khai.</p>
      <div class="row" data-p="gemini"><label class="lbl grow">Model<input name="GEMINI_MODEL" list="gML"></label><label class="lbl grow">API key<input name="GEMINI_API_KEY" type="password" autocomplete="off" placeholder="để trống = giữ nguyên"></label></div>
      <div class="row" data-p="openai_compat"><label class="lbl grow">Base URL<input name="LLM_BASE_URL" placeholder="http://localhost:11434/v1"></label><label class="lbl grow">Model<input name="LLM_MODEL" placeholder="qwen2.5:7b-instruct"></label><label class="lbl grow">API key (nếu có)<input name="LLM_API_KEY" type="password" autocomplete="off" placeholder="để trống = giữ nguyên"></label></div>
      <label style="display:flex;gap:8px;align-items:center;margin-top:10px;font-size:13px"><input type="checkbox" name="LLM_SEND_IMAGE" style="width:auto"><span>Gửi ảnh <b>crop vùng lỗi</b> (≤ 256 px) cho Trợ lý AI mô tả. Không bao giờ gửi ảnh gốc.</span></label>
      <div class="row" style="margin-top:12px"><button class="btn"><span>Lưu cấu hình AI</span></button><button type="button" class="btn primary" id="gT"><span>Kiểm tra kết nối AI</span></button><span class="meta" id="gM"></span></div><div id="gR" class="meta" style="margin-top:8px"></div><datalist id="gML"></datalist><div></div></form>
    <div class="card"><h3>Tài liệu SOP / FMEA</h3><div id="dL" class="meta"></div>
      <form id="dF" class="row" style="margin-top:10px"><input type="file" name="file" accept=".md,.txt,.csv" class="grow"><button class="btn"><span>Tải lên</span></button></form></div></div>
  <div class="card" id="rpC"><h3>Chu kỳ dữ liệu vận hành</h3><p class="meta" id="rpInfo"></p>
    <div class="row"><label style="display:flex;gap:8px;align-items:center;font-size:13px"><input type="checkbox" id="rpAuto" style="width:auto"><span>Tự đặt lại theo chu kỳ</span></label>
      <label class="lbl">Chu kỳ (giờ)<input id="rpH" type="number" step="0.5" min="0.05" max="168" style="width:100px"></label>
      <button class="btn" id="rpS"><span>Lưu</span></button><button class="btn primary" id="rpR"><span>Chạy lại từ đầu</span></button></div>
    <p class="meta">Đặt lại xóa toàn bộ dữ liệu vận hành, kể cả quyết định duyệt của trưởng QC, rồi phát lại từ đầu theo thời gian thực. Chỉ giữ một dòng nhật ký ghi việc đặt lại.</p></div>
  <div class="card"><h3>Đánh giá model <small>reports/eval.json</small></h3><div id="ev"></div></div>
  <div class="card"><h3>Nhật ký thay đổi gần đây</h3><div id="au">${'<div class="skel line"></div>'.repeat(3)}</div></div>`;
  const SEV = ["minor", "major", "critical"];
  const fill = st => {
    const m = st.model || {}, th = st.thresholds || {};
    $("#mInfo", el).innerHTML = `<p style="margin:0 0 6px">Đang dùng: <b>${esc(m.file || "chưa nạp mô hình")}</b> ${m.is_stub ?? st.is_stub ? badge("NEEDS_REVIEW").replace(/>[^<]+</, ">CHƯA NẠP MÔ HÌNH<") : badge("PASS").replace(/>[^<]+</, ">ĐÃ NẠP<")}</p>
      <p class="meta" style="margin:0">${(m.is_stub ?? st.is_stub) ? "Chưa có mô hình. Hãy tải tệp .pt lên bên dưới." : `Loại: ${esc(m.task || st.task)} · nạp lúc ${esc(fmtTime(m.loaded_at))}`}</p><p class="meta" style="margin:0">Nhận diện: ${(m.classes || st.model_classes || []).map(c => esc(CLASS_VI[c] || c)).join(", ")}</p>
      ${m.class_warning ? `<p class="err">${esc(m.class_warning)}</p>` : ""}`;
    const f = $("#tF", el); f.CONF_MIN.value = th.CONF_MIN ?? st.conf_min; f.CONF_HIGH.value = th.CONF_HIGH ?? st.conf_high; f.AREA_UPGRADE.value = th.AREA_UPGRADE ?? st.area_upgrade;
    const bs = th.BASE_SEVERITY || st.base_severity || {};
    $("#sev", el).innerHTML = Object.keys(CLASS_VI).filter(k => COLORS[k] || bs[k]).map(k => `<label class="lbl"><span><i style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${COLORS[k] || "#999"}"></i> ${esc(CLASS_VI[k])}</span>
      <select data-sev="${k}">${SEV.map(s => `<option ${bs[k] === s ? "selected" : ""}>${s}</option>`).join("")}</select></label>`).join("");
    const g = $("#gF", el); g.GEMINI_MODEL.value = st.gemini_model || ""; g.GEMINI_API_KEY.value = ""; g.LLM_SEND_IMAGE.checked = !!st.llm_send_image;
    const L = st.llm || {}; g.LLM_PROVIDER.value = L.provider || "gemini"; g.LLM_BASE_URL.value = L.base_url || ""; g.LLM_MODEL.value = L.provider === "openai_compat" ? (L.model || "") : ""; g.LLM_API_KEY.value = "";
    const sw = () => [...g.querySelectorAll("[data-p]")].forEach(r => { r.style.display = r.dataset.p === g.LLM_PROVIDER.value ? "" : "none"; }); sw(); g.LLM_PROVIDER.onchange = sw;
    $("#gInfo", el).textContent = st.gemini_key_set ? "Đã cấu hình khóa (không hiển thị). Trợ lý AI chỉ giải thích, không quyết định." + (st.ai_last_error ? " Lỗi gần nhất: " + st.ai_last_error : "") : "Trợ lý AI chưa kết nối, đang dùng phân tích theo mẫu.";
    $("#dL", el).innerHTML = (st.docs || []).filter(d => !/demo/i.test(d)).map(d => `<span class="chip">${esc(d)}</span>`).join(" ") || "Chưa có tài liệu.";
    const ev = st.eval;
    $("#ev", el).innerHTML = !ev ? `<p class="hint">Chưa có reports/eval.json (chờ best.pt và chạy scripts/evaluate.py). Không hiển thị số chưa đo.</p>`
      : `<div class="kpis">${[["mAP50", ev.mAP50 ?? ev.map50], ["mAP50-95", ev["mAP50-95"] ?? ev.map], ["Recall theo quyết định", ev.decision_recall], ["False reject", ev.false_reject], ["Chuyển người", ev.review_rate], ["Latency p95 (ms)", ev.latency_p95_ms ?? ev.latency?.p95]]
          .filter(([, v]) => v != null).map(([k, v]) => `<div class="kpi"><span>${k}</span><b>${typeof v === "number" && v <= 1 && !/ms/.test(k) ? pct(v) : fx(v, 1)}</b></div>`).join("")}</div>
        <details><summary class="meta">Toàn bộ JSON</summary><pre class="expl mono" style="font-size:11.5px">${esc(JSON.stringify(ev, null, 2))}</pre></details>`;
  };
  const load = async () => { fill(await api("/api/settings")); };
  const loadRp = async () => { const r = await api("/api/replay"); $("#rpAuto", el).checked = r.auto; $("#rpH", el).value = r.cycle_hours;
    $("#rpInfo", el).textContent = (r.auto ? `Tự đặt lại sau ${Math.floor((r.seconds_to_reset || 0) / 60)} phút. ` : "Tự đặt lại đang tắt. ") + (r.has_images ? `Dùng ${r.images} ảnh trong data/demo_images.` : "Chưa có ảnh pin trong data/demo_images nên chưa phát ảnh mới (xem README)."); };
  $("#rpS", el).onclick = async e => { const b = e.currentTarget; M.busy(b, true); try { await api("/api/replay", {method: "PUT", json: {auto: $("#rpAuto", el).checked, cycle_hours: +$("#rpH", el).value}}); M.toast("Đã lưu chu kỳ", "", "ok"); loadRp(); loadAudit(); } catch (ex) { M.toast("Lỗi", ex.message, "err"); } M.busy(b, false); };
  $("#rpR", el).onclick = async e => { if (!confirm("Xóa toàn bộ dữ liệu vận hành (kể cả quyết định duyệt) và chạy lại từ đầu?")) return; const b = e.currentTarget; M.busy(b, true);
    try { await api("/api/replay/reset", {method: "POST"}); M.toast("Đã chạy lại từ đầu", "Dữ liệu sẽ tăng dần theo thời gian thực.", "ok"); loadRp(); loadAudit(); } catch (ex) { M.toast("Lỗi", ex.message, "err"); } M.busy(b, false); };
  const loadAudit = async () => {
    const a = await api("/api/audit?limit=50"); const box = $("#au", el);
    box.innerHTML = a.length ? `<div class="tbl-wrap" style="max-height:340px"><table><tr><th>Lúc</th><th>Người</th><th>Hành động</th><th>Đối tượng</th><th>Cũ → Mới</th></tr>
      ${a.map(r => `<tr><td>${esc(fmtTime(r.at))}</td><td>${esc(r.user)}</td><td>${esc(r.action)}</td><td>${esc(r.target)}</td><td class="mono" style="white-space:normal;font-size:11.5px">${esc(String(r.old ?? ""))} → ${esc(String(r.new ?? ""))}</td></tr>`).join("")}</table></div>` : `<p class="hint">Chưa có bản ghi.</p>`;
  };
  // upload model bằng XHR để có tiến trình
  const mf = $("#mF", el), mi = $("input[type=file]", mf);
  mi.onchange = () => $("#mFn", el).textContent = mi.files[0] ? `${mi.files[0].name} · ${(mi.files[0].size / 1048576).toFixed(1)} MB` : "";
  mf.onsubmit = e => {
    e.preventDefault(); if (!mi.files[0]) return M.shake($(".drop", mf));
    const btn = $("#mB", el), bar = $("#mP", el), pt = $("#mPt", el); M.busy(btn, true); bar.classList.remove("hidden");
    const x = new XMLHttpRequest(); x.open("POST", "/api/settings/model"); x.setRequestHeader("Authorization", "Bearer " + QC.S.token); x.setRequestHeader("X-Admin-Unlock", "1");
    x.upload.onprogress = ev => { if (ev.lengthComputable) { const k = ev.loaded / ev.total * 100; $("i", bar).style.setProperty("--w", k / 100); pt.textContent = k < 100 ? `Đang tải ${k.toFixed(0)}%` : "Đang nạp thử và warm-up…"; } };
    x.onload = async () => {
      M.busy(btn, false); bar.classList.add("hidden"); $("i", bar).style.setProperty("--w", 0);
      if (x.status >= 200 && x.status < 300) { pt.textContent = ""; M.toast("Đã nạp model mới", "Detector đã hot-swap, không cần khởi động lại.", "ok"); fill(JSON.parse(x.responseText)); mf.reset(); $("#mFn", el).textContent = ""; QC.refreshCounts(); }
      else { let m = x.status; try { m = JSON.parse(x.responseText).detail; } catch {} pt.textContent = ""; M.toast("Không nạp được model", m + " · vẫn giữ model cũ.", "err", 7000); }
    };
    x.onerror = () => { M.busy(btn, false); bar.classList.add("hidden"); M.toast("Lỗi mạng khi tải model", "", "err"); };
    x.send(new FormData(mf));
  };
  $("#tF", el).onsubmit = async e => {
    e.preventDefault(); const f = e.target, b = $("button", f), body = {CONF_MIN: +f.CONF_MIN.value, CONF_HIGH: +f.CONF_HIGH.value, AREA_UPGRADE: +f.AREA_UPGRADE.value, BASE_SEVERITY: {}};
    $$("[data-sev]", f).forEach(s => body.BASE_SEVERITY[s.dataset.sev] = s.value);
    if (!(body.CONF_MIN > 0 && body.CONF_MIN < body.CONF_HIGH && body.CONF_HIGH < 1)) { $("#tM", el).textContent = "Cần 0 < CONF_MIN < CONF_HIGH < 1"; return M.shake(f); }
    M.busy(b, true); try { fill(await api("/api/settings/thresholds", {method: "PUT", json: body})); $("#tM", el).textContent = ""; M.toast("Đã lưu ngưỡng", "Áp dụng ngay cho ảnh kiểm tiếp theo.", "ok"); loadAudit(); }
    catch (ex) { $("#tM", el).textContent = ex.message; M.shake(f); } M.busy(b, false);
  };
  $("#gF", el).onsubmit = async e => {
    e.preventDefault(); const f = e.target, b = $("button", f), body = {GEMINI_MODEL: f.GEMINI_MODEL.value.trim(), LLM_SEND_IMAGE: f.LLM_SEND_IMAGE.checked, LLM_PROVIDER: f.LLM_PROVIDER.value, LLM_BASE_URL: f.LLM_BASE_URL.value.trim(), LLM_MODEL: f.LLM_MODEL.value.trim()};
    if (f.GEMINI_API_KEY.value) body.GEMINI_API_KEY = f.GEMINI_API_KEY.value;
    if (f.LLM_API_KEY.value) body.LLM_API_KEY = f.LLM_API_KEY.value;
    M.busy(b, true); try { fill(await api("/api/settings", {json: body})); M.toast("Đã lưu cấu hình Trợ lý AI", "", "ok"); } catch (ex) { $("#gM", el).textContent = ex.message; } M.busy(b, false);
  };
  $("#gT", el).onclick = async () => {
    const b = $("#gT", el), out = $("#gR", el); M.busy(b, true); out.textContent = "Đang gọi thử Trợ lý AI…";
    try {
      const r = await api("/api/settings/ai-test", {method: "POST"});
      $("#gML", el).innerHTML = (r.models || []).map(m => `<option value="${esc(m)}">`).join("");
      if (r.ok) { out.innerHTML = `<span style="color:var(--ok,#3c9)">Kết nối OK</span> · model <b>${esc(r.model)}</b>${r.switched ? " (tự chuyển sang model khả dụng, bấm Lưu để giữ)" : ""} · ${(r.models || []).length} model khả dụng`; if (r.switched && r.provider !== "openai_compat") $("#gF", el).GEMINI_MODEL.value = r.model; M.toast("Trợ lý AI đã kết nối", "", "ok"); }
      else { out.innerHTML = `<span class="err">Chưa kết nối: ${esc(r.error)}</span>${(r.models || []).length ? " · chọn model trong ô Model rồi Lưu" : ""}`; }
    } catch (ex) { out.textContent = ex.message; } M.busy(b, false);
  };
  $("#dF", el).onsubmit = async e => {
    e.preventDefault(); const b = $("button", e.target); M.busy(b, true);
    try { const r = await api("/api/settings/docs", {method: "POST", body: new FormData(e.target)}); M.toast("Đã lưu tài liệu", r.saved, "ok"); e.target.reset(); load(); } catch (ex) { M.toast("Lỗi tải tài liệu", ex.message, "err"); }
    M.busy(b, false);
  };
  load().catch(e => errBox($("#mInfo", el), e)); loadAudit().catch(e => errBox($("#au", el), e)); loadRp().catch(() => {});
}});

document.addEventListener("qc:login", () => { if (QC.S?.role === "lead") refreshAlerts(); });
})();
