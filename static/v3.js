/* v3: nối UI với API dữ liệu lớn, thống kê SQL, agent, trade-off, thuật ngữ */
(function () {
  const Q = window.QC; if (!Q) return;
  const {api, esc, h, $, $$, badge, COLORS, CLASS_VI} = Q;
  const nf = n => (n ?? 0).toLocaleString("vi-VN");
  const pc = r => ((r || 0) * 100).toFixed(2) + "%";
  const ico = n => window.icon ? window.icon(n, 18) : "";
  const oldIcon = window.icon;
  window.icon = (n, s) => oldIcon({overview: "stats", mfg04: "agents", history: "history"}[n] || n, s);
  const SIMTXT = "MÔ PHỎNG";
  const simBadge = () => "";

  /* ---- bộ lọc chung ---- */
  const filterBar = (el, onChange, extra = "") => {
    const bar = h(`<div class="card row"><label class="lbl">Ca<select id="fShift"><option value="">Tất cả</option><option>Ca 1 (06-14)</option><option>Ca 2 (14-22)</option><option>Ca 3 (22-06)</option></select></label>
      <label class="lbl">Trạm<input id="fSt" placeholder="QC-01" style="width:90px"></label>
      <label class="lbl">Từ ngày<input id="fFrom" type="date"></label><label class="lbl">Đến ngày<input id="fTo" type="date"></label>${extra}
      <button class="btn" id="fGo"><span>Lọc</span></button></div>`);
    $("#fGo", bar).onclick = onChange; el.append(bar);
    return () => { const q = new URLSearchParams(); const m = {sim: "#fSim", shift: "#fShift", station: "#fSt", date_from: "#fFrom", date_to: "#fTo", batch_id: "#fB", status: "#fStatus", decision: "#fDec", cls: "#fCls"};
      for (const k in m) { const e = $(m[k], bar); if (e && e.value.trim()) q.set(k, e.value.trim()); } return q; };
  };

  /* ---- Lịch sử: danh sách ảo + keyset ---- */
  const ROW = 42;
  Q.PAGES.history.render = function (el) {
    const getQ = filterBar(el, () => reset(), `<label class="lbl">Mã lô<input id="fB" style="width:110px"></label>
      <label class="lbl">Trạng thái<select id="fStatus"><option value="">Tất cả</option><option value="PASS">PASS</option><option value="FAIL">FAIL</option><option value="PENDING_REVIEW">Chờ duyệt</option><option value="REVIEWED">Đã duyệt</option></select></label>
      <label class="lbl">Quyết định AI<select id="fDec"><option value="">Tất cả</option><option>PASS</option><option>FAIL</option><option>NEEDS_REVIEW</option></select></label>
      <label class="lbl">Loại lỗi<select id="fCls"><option value="">Tất cả</option>${Object.keys(CLASS_VI).filter(k => COLORS[k]).map(k => `<option value="${esc(k)}">${esc(CLASS_VI[k])}</option>`).join("")}</select></label>`);
    el.append(h(`<div class="card"><div class="row" style="align-items:center"><b id="hCnt">Đang tải…</b><span class="meta" id="hMs"></span></div>
      <div class="vl-head"><span>#</span><span>Thời gian</span><span>Lô</span><span>Trạm</span><span>Quyết định</span><span>Lỗi</span></div>
      <div id="vl" class="vl" tabindex="0" aria-label="Danh sách kiểm tra, cuộn để tải thêm"><div id="vlSp" class="vl-sp"></div></div></div>`));
    const vl = $("#vl", el), sp = $("#vlSp", el);
    let rows = [], cursor = null, done = false, loading = false, gen = 0;
    const draw = () => {
      const top = Math.max(0, Math.floor(vl.scrollTop / ROW) - 6), n = Math.ceil(vl.clientHeight / ROW) + 12;
      sp.style.height = rows.length * ROW + (done ? 0 : ROW) + "px";
      const frag = document.createDocumentFragment();
      for (let i = top; i < Math.min(rows.length, top + n); i++) {
        const r = rows[i], d = h(`<div class="vl-row" style="top:${i * ROW}px" role="button" tabindex="0"><span>#${r.id}</span><span>${esc(Q.fmtTime(r.created_at))}</span><span>${esc(r.batch_id || "")}</span><span>${esc(r.station || "")}</span>
          <span>${badge(r.final_decision || r.auto_decision || r.status)} ${simBadge(r)}</span><span>${r.defective ? "có" : "không"}</span></div>`);
        d.onclick = async () => { try { Q.openDetail(await api("/api/inspections/" + r.id)); } catch (e) { M.toast("Không mở được", e.message, "err"); } };
        frag.append(d);
      }
      $$(".vl-row", sp).forEach(x => x.remove()); sp.append(frag);
      $("#hCnt", el).textContent = `${nf(rows.length)} bản ghi đã tải${done ? " (hết)" : ""}`;
    };
    const more = async () => {
      if (loading || done) return; loading = true; const g = gen;
      const q = getQ(); q.set("limit", 100); if (cursor) q.set("cursor", cursor); const first = !cursor; if (first) q.set("count", 1);
      const t0 = performance.now();
      try { const r = await api("/api/inspections/page?" + q); if (g !== gen) return;
        rows.push(...r.items); cursor = r.next_cursor; if (!cursor) done = true;
        if (first && r.total != null) $("#hMs", el).textContent = `Tổng khớp bộ lọc: ${nf(r.total)} · trang đầu ${Math.round(performance.now() - t0)} ms`;
      } catch (e) { done = true; M.toast("Lỗi tải lịch sử", e.message, "err"); }
      loading = false; draw();
    };
    const reset = () => { gen++; rows = []; cursor = null; done = false; loading = false; vl.scrollTop = 0; more(); };
    vl.onscroll = () => { draw(); if (vl.scrollTop + vl.clientHeight > sp.offsetHeight - ROW * 15) more(); };
    reset();
  };

  /* ---- Tổng quan ---- */
  Q.page("overview", {title: "Tổng quan", icon: "", sec: "Phân tích", render(el) {
    const body = h(`<div></div>`);
    const getQ = filterBar(el, () => load());
    el.append(body);
    const load = async () => {
      body.innerHTML = `<div class="kpis">${'<div class="kpi"><div class="skel line"></div></div>'.repeat(6)}</div>`;
      const q = getQ(), qs = q.toString();
      try {
        const [o, ts, cl] = await Promise.all([api("/api/stats/overview?" + qs), api("/api/stats/timeseries?" + qs), api("/api/stats/dimension?by=machine&sort=rate&limit=10&min_n=20&" + qs)]);
        body.innerHTML = `<div class="kpis"><div class="kpi"><span>Tổng kiểm tra</span><b>${nf(o.total)}</b></div><div class="kpi red"><span>Có lỗi</span><b>${nf(o.defective)}</b></div>
          <div class="kpi amber"><span>Tỉ lệ lỗi</span><b>${pc(o.defect_rate)}</b></div><div class="kpi red"><span>FAIL đã chốt</span><b>${nf(o.fail_final)}</b></div>
          <div class="kpi amber"><span>Chờ duyệt</span><b>${nf(o.pending)}</b></div><div class="kpi"><span>Tỉ lệ chuyển người</span><b>${pc(o.review_rate)}</b></div></div>
          <p class="meta">Dữ liệu từ ${esc(o.from || "")} đến ${esc(o.to || "")}</p>
          <div class="card"><h3>Tỉ lệ lỗi theo thời gian <small>gộp theo ${esc(ts.bucket)}</small></h3><div class="chart-box"><canvas id="oT"></canvas></div></div>
          <div class="grid2"><div class="card"><h3>Lỗi theo loại</h3><div class="chart-box sm"><canvas id="oC"></canvas></div></div>
            <div class="card"><h3>Tỉ lệ lỗi theo ca và trạm</h3><div class="chart-box sm"><canvas id="oS"></canvas></div></div></div>
          <div class="card"><h3>Máy có tỉ lệ lỗi cao nhất <small>≥ 20 sản phẩm</small></h3><div class="tbl-wrap"><table><tr><th>Máy</th><th class="num">SP</th><th class="num">Có lỗi</th><th class="num">Tỉ lệ</th></tr>
            ${cl.rows.map(r => `<tr><td>${esc(r.key)}</td><td class="num">${nf(r.n)}</td><td class="num">${nf(r.defective)}</td><td class="num"><b>${pc(r.rate)}</b></td></tr>`).join("") || '<tr><td colspan="4">Không có dữ liệu.</td></tr>'}</table></div></div>`;
        Q.killCharts();
        Q.mkChart($("#oT", body), {type: "line", data: {labels: ts.points.map(p => p.label), datasets: [{label: "Tỉ lệ lỗi (%)", data: ts.points.map(p => p.rate * 100), borderColor: CV("accent"), backgroundColor: "transparent", pointRadius: ts.points.length > 80 ? 0 : 3, tension: .2}]}, options: {plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true, ticks: {callback: v => v + "%"}}, x: {ticks: {maxTicksLimit: 10}}}}});
        const cls = Object.keys(o.by_class || {});
        Q.mkChart($("#oC", body), {type: "bar", data: {labels: cls.map(c => CLASS_VI[c] || c), datasets: [{data: cls.map(c => o.by_class[c]), backgroundColor: cls.map(c => COLORS[c] || CV("accent")), borderRadius: 6}]}, options: {plugins: {legend: {display: false}}}});
        const sh = o.by_shift || [], st = o.by_station || [];
        Q.mkChart($("#oS", body), {type: "bar", data: {labels: [...sh, ...st].map(x => x.key), datasets: [{label: "Tỉ lệ lỗi (%)", data: [...sh, ...st].map(x => x.rate * 100), backgroundColor: CV("accent"), borderRadius: 6}]}, options: {plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true}}}});
      } catch (e) { body.innerHTML = `<div class="card"><p class="err"></p></div>`; $(".err", body).textContent = "Lỗi tải: " + e.message; }
    };
    const onTheme = () => load(); window.addEventListener("themechange", onTheme);
    load(); return () => { window.removeEventListener("themechange", onTheme); Q.killCharts(); };
  }});

  /* ---- Agent (checklist MFG-04) ---- */
  Q.page("mfg04", {title: "Agent MFG-04", icon: "", sec: "Điều phối", render(el) {
    el.innerHTML = `<div class="banner ok" style="margin:0 0 14px">Mỗi tác tử có hai phần: phần code tính chính xác (solver, thống kê) và phần LLM chỉ giải thích. Trạng thái dưới đây lấy từ hệ thống đang chạy.</div><div id="agL">Đang tải…</div>`;
    api("/api/agents").then(r => {
      $("#agL", el).innerHTML = `<p class="meta">Trợ lý AI CellGuard: ${r.llm ? "đã cấu hình" : "chưa có khóa, dùng giải thích dự phòng viết sẵn"}</p><div class="grid2">${r.agents.map(a => `<div class="card"><h3>${esc(a.name_vi)} <small>${esc(a.module)}</small></h3>
        <p>${a.status === "ok" ? '<span class="badge b-PASS">Đã có</span>' : `<span class="badge b-NEEDS_REVIEW">${esc(a.status)}</span>`}</p>
        <p><b>Code tính:</b> ${esc(a.role_deterministic)}</p><p><b>LLM giải thích:</b> ${esc(a.role_llm)}</p>
        <p class="meta mono">${(a.endpoints || []).map(esc).join(" · ")}</p>
        <p class="meta">${a.last_run ? "Lần chạy gần nhất: " + esc(Q.fmtTime(a.last_run.at || a.last_run.created_at || "")) : "Chưa chạy lần nào."}${a.metrics && Object.keys(a.metrics).length ? " · " + Object.entries(a.metrics).map(([k, v]) => esc(k) + ": " + esc(typeof v === "object" ? JSON.stringify(v) : v)).join(", ") : ""}</p></div>`).join("")}</div>`;
    }).catch(e => { $("#agL", el).textContent = "Lỗi: " + e.message; });
  }});

  const mv = (id, after) => { const O = Q.ORDER; O.splice(O.indexOf(id), 1); O.splice(O.indexOf(after) + 1, 0, id); };
  mv("overview", "stats"); mv("mfg04", "agents");
  /* ---- Thuật ngữ từ API (giữ bản local làm dự phòng) ---- */
  const gl = Q.PAGES.glossary;
  if (gl) { const local = gl.render; gl.render = async function (el) {
    local.call(this, el);
    try { const r = await api("/api/glossary"); const T = (r.terms || []).filter(t => !/mô phỏng|giả lập|demo|seed|stub/i.test(t.term + " " + t.plain)); if (!T.length) return;
      const G = {quality: "Chất lượng", ai: "AI", planning: "Lập lịch", maintenance: "Bảo trì", ui: "Giao diện"};
      const draw = q => { q = (q || "").toLowerCase();
        $("#glList", el).innerHTML = T.filter(t => !q || (t.term + t.plain + t.tip).toLowerCase().includes(q)).map(t => `<dt>${esc(t.term)}<small>${esc(t.plain)} · ${esc(G[t.group] || t.group)}</small></dt><dd>${esc(t.tip)}${t.example ? `<span class="meta">${esc(t.example)}</span>` : ""}</dd>`).join("") || "<dd>Không có thuật ngữ khớp.</dd>"; };
      $("small", $("h3", el)).textContent = T.length + " mục"; draw(); $("#glQ", el).oninput = e => draw(e.target.value);
    } catch {} }; }

  /* ---- Phương án đánh đổi trong trang lập lịch ---- */
  const host = $("#pages");
  const mo = new MutationObserver(() => {
    const pv = $("#planView"); if (!pv || $("#optBox", pv)) return;
    const m = (pv.textContent.match(/Phương án #(\d+)/) || [])[1]; if (!m || pv.querySelector(".skel")) return;
    const box = h(`<div class="card" id="optBox"><h3>4 phương án đánh đổi <small>số liệu do solver và SQL tính, xếp hạng theo quy tắc cố định</small></h3><div id="optB">Đang tải…</div></div>`);
    pv.append(box);
    api(`/api/plan/${m}/options`).then(r => {
      $("#optB", box).innerHTML = `<p class="meta">${esc(r.recommendation_reason || "")} · ${esc(r.computed_by || "")}</p><div class="grid2">${r.options.map(o => `<div class="card ${o.is_recommended ? "rec" : ""}" style="${o.is_recommended ? "border-color:var(--accent)" : ""}">
        <h3>${esc(o.id)}. ${esc(o.name_vi)} ${o.is_recommended ? '<span class="badge b-PASS">Đề xuất</span>' : ""} ${o.feasible ? "" : '<span class="badge b-FAIL">Không khả thi</span>'}</h3><p class="meta">${esc(o.description)}</p>
        <p class="meta">Trễ có trọng số ${o.kpi.weighted_tardiness} · tổng trễ ${o.kpi.total_tardiness_h} h · makespan ${o.kpi.makespan_h} h · ${o.kpi.late_orders} đơn trễ · sản lượng ${o.kpi.output_in_horizon}</p>
        <p class="meta">Rủi ro chất lượng: <b>${esc(o.quality_risk.level)}</b> ${esc(o.quality_risk.detail || "")}</p>
        ${(o.deferred || []).length ? `<p class="meta">Đơn hoãn: ${o.deferred.map(esc).join(", ")}</p>` : ""}${(o.material_shortage || []).length ? `<p class="meta">Thiếu vật tư: ${o.material_shortage.map(s => esc(s.type) + " " + s.shortage).join(", ")}</p>` : ""}
        <ul>${(o.pros || []).map(p => `<li>+ ${esc(p)}</li>`).join("")}${(o.cons || []).map(p => `<li>- ${esc(p)}</li>`).join("")}</ul></div>`).join("")}</div>
        <p class="meta">${esc(r.note || "")} Lời giải thích bằng Trợ lý AI nằm ở nút "Giải thích" phía trên; nếu chưa có khóa thì dùng bản viết sẵn.</p>`;
    }).catch(e => { $("#optB", box).textContent = "Không tải được: " + e.message; });
  });
  mo.observe(host, {childList: true, subtree: true});
})();
