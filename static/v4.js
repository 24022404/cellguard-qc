/* v4: bản sản phẩm – menu 5 nhóm, trang chủ theo vai trò, hướng dẫn 3 bước, mô tả mỗi trang,
   báo cáo lô, nhật ký kiểm toán, Về hệ thống, menu người dùng. Chạy sau app.js/ops.js/v3.js. */
(function () {
  const Q = window.QC; if (!Q) return;
  const {api, esc, h, $, $$, badge, CLASS_VI, fmtTime} = Q, PAGES = Q.PAGES;
  const nf = n => (n ?? 0).toLocaleString("vi-VN");
  const isLead = () => Q.S?.role === "lead";
  const ico = (n, s) => window.icon(n, s || 18);
  const SAFE_ROLE = r => r === "lead" ? "Trưởng QC" : "Công nhân trạm QC";

  /* ---------- tên trang, nhóm menu, câu mô tả ---------- */
  const META = {
    home: ["Trang chủ", "Bắt đầu từ đây: việc cần làm hôm nay và kết quả gần nhất."],
    inspect: ["Kiểm tra ảnh pin", "Chọn ảnh cell pin chụp tại trạm, hệ thống khoanh vùng lỗi và cho biết đạt hay không đạt. Ảnh nghi ngờ tự chuyển cho Trưởng QC."],
    live: ["Trạm trực tiếp", "Xem ảnh vừa được trạm chụp và kết quả ngay lập tức. Không cần thao tác, chỉ chú ý khi có ảnh không đạt."],
    history: ["Lịch sử kiểm tra", "Tìm lại mọi ảnh đã kiểm tra theo lô, ca, trạm hoặc kết quả. Bấm vào một dòng để xem ảnh và lý do."],
    review: ["Ảnh cần duyệt", "Các ảnh hệ thống chưa chắc chắn hoặc có lỗi nặng đang chờ bạn. Hãy chấp nhận cho qua hoặc loại bỏ, ghi ngắn gọn lý do (HITL: người duyệt trước khi loại bỏ)."],
    stats: ["Thống kê theo lô", "Xem tỉ lệ lỗi của từng lô và lô nào bất thường. Chọn một lô để tải báo cáo CSV hoặc PDF."],
    overview: ["Tổng quan chất lượng", "Bức tranh chung về chất lượng theo thời gian, ca và máy để biết nên chú ý ở đâu. Lọc theo ca, trạm hoặc ngày."],
    audit: ["Nhật ký kiểm toán", "Ghi lại ai đã duyệt, đổi cài đặt hay chấp nhận kế hoạch, vào lúc nào và vì sao. Dùng để đối chiếu khi cần."],
    alerts: ["Cảnh báo SPC", "Cảnh báo khi tỉ lệ lỗi lệch khỏi mức bình thường (SPC: theo dõi biến động chất lượng). Thấy lô bất thường thì sang Truy vết để tìm nguyên nhân."],
    maint: ["Bảo trì máy (FFT)", "Theo dõi rung động máy bằng phân tích tần số (FFT) để biết máy nào cần bảo trì trước khi hỏng."],
    trace: ["Truy vết lô & RCA", "Chọn lô nhiều lỗi, hệ thống lần ngược tới lô vật tư, máy hoặc ca nghi ngờ và gợi ý nguyên nhân gốc (RCA)."],
    plan: ["Lập lịch OR-Tools", "Nhập tình huống như máy hỏng hay lô vật tư lỗi, bộ giải OR-Tools xếp lại lịch chuyền. Bạn xem các phương án rồi duyệt."],
    agents: ["Xử lý sự cố đa tác tử", "Cho nhiều tác tử AI phối hợp xem xét sự cố theo từng bước. Kết quả chỉ là đề xuất, bạn quyết định."],
    mfg04: ["Các tác tử AI", "Danh sách tác tử trong hệ thống: việc nào do code tính chính xác, việc nào do AI giải thích."],
    glossary: ["Thuật ngữ", "Giải thích các từ kỹ thuật bằng tiếng Việt đơn giản. Tra tại đây khi gặp từ lạ."],
    about: ["Về hệ thống", "Cách hệ thống hoạt động, dữ liệu dùng để huấn luyện mô hình và những giới hạn cần biết."],
    settings: ["Cài đặt", "Nạp mô hình nhận diện, chỉnh ngưỡng tin cậy và cấu hình trợ lý AI. Mọi thay đổi đều được ghi nhật ký."]
  };
  const GROUPS = [
    {name: "Kiểm tra", ids: ["home", "inspect", "live", "history"]},
    {name: "Cần duyệt", ids: ["review"]},
    {name: "Báo cáo", ids: ["stats", "overview", "audit"]},
    {name: "Phân tích nâng cao", adv: true, ids: ["alerts", "maint", "trace", "plan", "agents", "mfg04"]},
    {name: "Cài đặt", ids: ["settings", "glossary", "about"]}
  ];
  const groupOf = id => GROUPS.find(g => g.ids.includes(id));

  /* ---------- trang mới: đăng ký ---------- */
  Q.page("home", {title: META.home[0], render: renderHome});
  Q.page("audit", {title: META.audit[0], lead: true, render: renderAudit});
  Q.page("about", {title: META.about[0], render: renderAbout});
  Object.keys(META).forEach(id => { if (PAGES[id]) PAGES[id].title = META[id][0]; });
  window.icon = (oldIcon => (n, s) => oldIcon(n === "mfg04" ? "agents" : n === "overview" ? "stats" : n, s))(window.icon);
  window.icon = (oldIcon => (n, s) => oldIcon({home: "home", audit: "audit", about: "about"}[n] || n, s))(window.icon);

  const allowedP = id => PAGES[id] && (PAGES[id].admin ? Q.adminOn() : (!PAGES[id].lead || isLead()));

  /* ---------- trạng thái "chưa nạp mô hình" ---------- */
  const modelMissing = () => !!Q.CFG?.is_stub;
  function setupCard() {
    const lead = isLead();
    const el = h(`<div class="setup card" role="status"><div class="setup-i">${ico("settings", 22)}</div>
      <div class="grow"><b>Chưa nạp mô hình nhận diện lỗi</b>
      <p>Hệ thống chưa thể đưa ra kết quả kiểm tra thật cho tới khi có mô hình. Hãy báo quản trị viên nạp mô hình.</p></div>
</div>`);
    return el;
  }
  async function refreshConfig() {
    try { const c = await api("/api/config"); if (Q.CFG) Object.assign(Q.CFG, c); updateChip(); } catch {}
  }
  function updateChip() {
    const chip = $("#modelChip"); if (!chip) return;
    const miss = modelMissing();
    chip.className = "chip" + (miss ? " warn" : "");
    chip.innerHTML = `<i class="dot ${miss ? "amber" : "live"}"></i>${miss ? "Chưa nạp mô hình" : "Mô hình sẵn sàng"}`;
    chip.title = miss ? "Chưa có mô hình nhận diện lỗi" : "Mô hình nhận diện lỗi đang chạy";
    chip.onclick = miss && Q.adminOn() ? () => Q.open("settings") : null;
    chip.style.cursor = chip.onclick ? "pointer" : "";
  }

  /* ---------- menu trái ---------- */
  const advKey = () => "qc_adv_open_" + (Q.S?.username || "");
  window.buildNav = function () {
    const nav = $("#tabs"); nav.innerHTML = "";
    const advOpen = localStorage.getItem(advKey()) === "1";
    GROUPS.forEach(g => {
      const ids = g.ids.filter(allowedP); if (!ids.length) return;
      const open = !g.adv || advOpen;
      const box = h(`<div class="grp ${g.adv ? "adv" : ""}" data-grp="${esc(g.name)}"></div>`);
      const head = h(g.adv
        ? `<button class="grp-h" aria-expanded="${open}" aria-controls="grp-${ids[0]}"><span>${esc(g.name)}</span><span class="chev">${ico("chev", 14)}</span></button>`
        : `<div class="grp-h static"><span>${esc(g.name)}</span></div>`);
      const body = h(`<div class="grp-b" id="grp-${ids[0]}" ${open ? "" : "hidden"}></div>`);
      ids.forEach(id => {
        const b = h(`<button class="tab-btn" data-tab="${id}"><span class="ti">${ico(id)}</span><span class="tl">${esc(PAGES[id].title)}</span><span class="pill" id="pill-${id}"></span></button>`);
        b.onclick = () => { Q.open(id); document.body.classList.remove("nav-open"); };
        body.append(b);
      });
      if (g.adv) head.onclick = () => {
        const nowOpen = body.hidden; body.hidden = !nowOpen; head.setAttribute("aria-expanded", nowOpen);
        localStorage.setItem(advKey(), nowOpen ? "1" : "0");
      };
      box.append(head, body); nav.append(box);
    });
  };

  /* ---------- mở trang: chuyển nhanh, không chặn thao tác ---------- */
  let navSeq = 0;
  const skelHtml = `<div class="pskel" aria-hidden="true"><div class="skel line w60"></div><div class="skel block"></div><div class="skel block short"></div></div>`;
  const textFor = id => id === "home" ? (isLead() ? "Việc cần bạn xử lý hôm nay nằm ngay dưới. Bấm vào từng dòng để đến nơi xử lý." : "Bắt đầu từ đây: chọn ảnh pin cần kiểm tra, hoặc xem lại kết quả gần nhất.") : (META[id] || [])[1];
  function lead(id) { return h(`<p class="page-lead">${esc(textFor(id) || "")}</p>`); }
  function wrap(id) {
    const p = PAGES[id]; if (!p || p._w4) return; p._w4 = true;
    const orig = p.render, text = textFor(id);
    p.render = function (el) {
      const L = text ? lead(id) : null, sk = h(skelHtml);
      if (L) el.append(L); el.append(sk);
      const mo = new MutationObserver(() => {
        if (L && el.firstElementChild !== L) el.prepend(L);
        if (sk.isConnected && [...el.children].some(c => c !== L && c !== sk)) sk.remove();
      });
      mo.observe(el, {childList: true});
      let res; try { res = orig.call(this, el); } catch (e) { mo.disconnect(); throw e; }
      if (L && !L.isConnected) el.prepend(L);
      Promise.resolve(res).finally(() => setTimeout(() => { sk.remove(); }, 0));
      return res;
    };
    if (id === "inspect") {
      const r = p.render;
      p.render = function (el) { const x = r.call(this, el); gateInspect(el); return x; };
    }
  }
  function gateInspect(el) {
    const run = () => {
      const f = $("#inspectForm", el); if (!f) return;
      const labels = $$("label.lbl", f);
      labels.forEach(l => { const t = l.firstChild; if (t?.nodeType === 3 && t.nodeValue.trim() === "Mã lô") t.nodeValue = "Mã lô (nhóm ảnh cùng một đợt sản xuất)"; if (t?.nodeType === 3 && t.nodeValue.trim() === "Trạm") t.nodeValue = "Trạm chụp ảnh"; });
      const dz = $("#drop", f); if (dz) { const hint = $("#fileInfo", dz); if (hint && /camera/.test(hint.textContent)) hint.textContent = "Ảnh JPG hoặc PNG chụp từ camera trạm. Chọn được nhiều ảnh một lần."; }
      if (modelMissing() && !$(".setup", el)) {
        f.before(setupCard());
        $("#inspectBtn", f).disabled = true; $("#drop", f)?.classList.add("disabled");
        $("input[type=file]", f).disabled = true;
      }
    };
    refreshConfig().then(run); run();
  }
  Object.keys(PAGES).forEach(wrap);

  window.openPage = Q.open = async function (id) {
    if (!allowedP(id)) return;
    const seq = ++navSeq, g = groupOf(id);
    curPage?.cleanup?.(); curPage = null;
    $$(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === id));
    if (g?.adv) { const body = $(`[data-grp="${g.name}"] .grp-b`); if (body?.hidden) { body.hidden = false; $(`[data-grp="${g.name}"] .grp-h`).setAttribute("aria-expanded", "true"); } }
    $("#pageTitle").textContent = PAGES[id].title; document.title = PAGES[id].title + " – CellGuard QC";
    const host = $("#pages"), old = host.firstElementChild;
    if (old) { old.classList.add("out"); await M.wait(100); if (seq !== navSeq) return; }
    const el = h(`<div class="page" data-page="${id}"></div>`);
    host.replaceChildren(el); history.replaceState(null, "", "#p=" + id); window.scrollTo({top: 0});
    curPage = {id, cleanup: null};
    try {
      const c = await PAGES[id].render(el);
      if (seq !== navSeq) { c?.(); return; }
      curPage.cleanup = c || null;
    } catch (e) {
      console.error(e); if (seq !== navSeq) return;
      el.replaceChildren(h(`<div class="card err-card"><b>Không tải được trang này</b><p>Có thể máy chủ đang bận hoặc mất kết nối. Bấm "Thử lại"; nếu vẫn lỗi, báo người phụ trách hệ thống.</p><button class="btn" data-retry><span>Thử lại</span></button></div>`));
      $("[data-retry]", el).onclick = () => Q.open(id);
    }
  };
  $("#tabs").addEventListener("click", () => {});
  document.addEventListener("click", e => {
    const o = e.target.closest("[data-open]"); if (o) { e.preventDefault(); Q.open(o.dataset.open); }
  });

  /* ---------- trang chủ ---------- */
  const skRows = n => Array.from({length: n}, () => `<div class="skel line"></div>`).join("");
  function recThumb(r) {
    const t = h(`<button class="rthumb" type="button"><div class="rt-img"></div><div class="rt-m">${badge(r.final_decision || r.auto_decision || r.status)}<span class="meta">${esc(r.batch_id || "")}</span></div>
      <div class="meta">${(r.detections || []).length ? (r.detections.length + " lỗi") : "Không có lỗi"} · ${esc(fmtTime(r.created_at).slice(5))}</div></button>`);
    $(".rt-img", t).replaceWith(vizEl(r, {animate: false}));
    t.onclick = async () => { try { Q.openDetail(await api("/api/inspections/" + r.id)); } catch (e) { M.toast("Không mở được", e.message, "err"); } };
    return t;
  }
  async function renderHome(el) {
    await refreshConfig();
    const lead_ = isLead(), wrapEl = h(`<div class="home"></div>`); el.append(wrapEl);
    if (modelMissing()) wrapEl.append(setupCard());
    if (!lead_) {
      wrapEl.append(h(`<section class="card hero-act"><div class="grow"><h2>Kiểm tra ảnh pin</h2><p>Chọn ảnh cell pin chụp tại trạm. Chỉ mất vài giây, hệ thống sẽ cho biết đạt hay không đạt và chỉ ra chỗ lỗi.</p></div>
        <button class="btn primary xl" data-open="inspect" ${modelMissing() ? "disabled" : ""}><span>Kiểm tra ảnh pin</span><i class="arrow">→</i></button></section>`));
      const box = h(`<section class="card"><h3>Kết quả gần nhất <button class="btn ghost sm" data-open="history"><span>Xem tất cả</span></button></h3><div class="rgrid">${skRows(3)}</div></section>`);
      wrapEl.append(box);
      try {
        const rows = await api("/api/inspections?limit=6"), grid = $(".rgrid", box);
        if (!rows.length) grid.outerHTML = `<div class="empty"><b>Chưa có kết quả nào.</b><br>Bấm "Kiểm tra ảnh pin" để kiểm tra ảnh đầu tiên.</div>`;
        else { grid.replaceChildren(...rows.map(recThumb)); M.stagger(grid); }
      } catch (e) { $(".rgrid", box).outerHTML = `<p class="err">Không tải được kết quả gần nhất: ${esc(e.message)}</p>`; }
      wrapEl.append(h(`<details class="card more"><summary>Hệ thống hoạt động thế nào?</summary><ol class="steps3"><li><b>Chọn ảnh</b>Ảnh cell pin chụp tại trạm.</li><li><b>Hệ thống kiểm tra</b>Khoanh vùng vết móp, xước, gấp nếp, nhiễm bẩn.</li><li><b>Nhận kết quả</b>Đạt, không đạt, hoặc chuyển Trưởng QC nếu chưa chắc.</li></ol></details>`));
      return;
    }
    // ---- Trưởng QC ----
    const todo = h(`<section class="card todo"><h3>Cần xử lý hôm nay</h3><div class="todo-b">${skRows(3)}</div></section>`);
    wrapEl.append(todo);
    const kp = h(`<section class="home-kpis"></section>`); wrapEl.append(kp);
    const ch = h(`<section class="card"><h3>Tỉ lệ lỗi theo thời gian <button class="btn ghost sm" data-open="overview"><span>Xem tổng quan đầy đủ</span></button></h3><div class="chart-box sm"><canvas id="hmC"></canvas></div></section>`);
    wrapEl.append(ch);
    const [q, al, mt, ov, ts] = await Promise.all([
      api("/api/review/queue").catch(() => null), api("/api/alerts").catch(() => null), api("/api/maintenance").catch(() => null),
      api("/api/stats/overview").catch(() => null), api("/api/stats/timeseries").catch(() => null)]);
    const rows = [];
    if (q && q.length) rows.push(["review", `${q.length} ảnh đang chờ bạn duyệt`, "Hệ thống chưa chắc chắn hoặc thấy lỗi nặng, cần bạn quyết định.", "review", "warn"]);
    if (al && al.counts?.total) rows.push(["alerts", `${al.counts.total} cảnh báo chất lượng${al.counts.critical ? ` (${al.counts.critical} nghiêm trọng)` : ""}`, "Tỉ lệ lỗi của lô hoặc ca vượt mức bình thường.", "alerts", al.counts.critical ? "bad" : "warn"]);
    (mt?.machines || []).filter(m => m.status && m.status !== "OK").forEach(m => rows.push(["maint", `Máy ${m.machine} ${m.status === "MAINTENANCE" ? "cần bảo trì" : "có dấu hiệu bất thường"}`, (m.reasons || [])[0] || "Rung động vượt mức bình thường.", "maint", m.status === "MAINTENANCE" ? "bad" : "warn"]));
    $(".todo-b", todo).innerHTML = rows.length ? rows.map(r => `<button class="todo-row ${r[4]}" data-open="${r[3]}"><span class="tr-i">${ico(r[0], 20)}</span><span class="grow"><b>${esc(r[1])}</b><small>${esc(r[2])}</small></span><span class="tr-go">${ico("right", 18)}</span></button>`).join("")
      : `<div class="empty ok"><span class="ei">${ico("check", 30)}</span><b>Hôm nay chưa có việc cần xử lý.</b><br>Khi có ảnh cần duyệt, cảnh báo hoặc máy cần bảo trì, chúng sẽ hiện ngay tại đây.</div>`;
    M.stagger($(".todo-b", todo));
    if (ov) kp.innerHTML = [["Đã kiểm tra", nf(ov.total)], ["Tỉ lệ lỗi", ((ov.defect_rate || 0) * 100).toFixed(1) + "%"], ["Chờ duyệt", nf(ov.pending)], ["Chuyển người kiểm", ((ov.review_rate || 0) * 100).toFixed(1) + "%"]]
      .map(k => `<div class="kpi"><span>${k[0]}</span><b>${k[1]}</b></div>`).join("");
    if (ts?.points?.length) {
      Q.mkChart($("#hmC", ch), {type: "line", data: {labels: ts.points.map(p => p.label), datasets: [{label: "Tỉ lệ lỗi (%)", data: ts.points.map(p => p.rate * 100), borderColor: CV("accent"), backgroundColor: "transparent", pointRadius: ts.points.length > 60 ? 0 : 3, tension: .25}]},
        options: {plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true, ticks: {callback: v => v + "%"}}, x: {ticks: {maxTicksLimit: 8}}}}});
    } else $(".chart-box", ch).outerHTML = `<div class="empty">Chưa có dữ liệu theo thời gian. Biểu đồ hiện khi đã có ảnh được kiểm tra.</div>`;
    const onTheme = () => Q.open("home"); window.addEventListener("themechange", onTheme);
    return () => { window.removeEventListener("themechange", onTheme); Q.killCharts(); };
  }
  /* ---------- báo cáo lô (CSV / PDF) trong trang Thống kê ---------- */
  async function download(url, name) {
    try {
      const r = await fetch(url, {headers: {Authorization: "Bearer " + Q.S.token}});
      if (!r.ok) throw new Error(r.status === 404 ? "Không tìm thấy lô này." : "Máy chủ trả lỗi " + r.status);
      const b = await r.blob(), a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = name; document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    } catch (e) { M.toast("Không tải được báo cáo", e.message, "err"); }
  }
  const stats = PAGES.stats, statsR = stats.render;
  stats.render = function (el) {
    const r = statsR.call(this, el);
    const card = h(`<section class="card report"><h3>Báo cáo một lô</h3><div class="row"><label class="lbl">Chọn lô<select id="rpLot"><option value="">Đang tải danh sách lô…</option></select></label>
      <button class="btn" id="rpCsv" disabled>${ico("download", 16)}<span>Tải CSV</span></button><button class="btn" id="rpPdf" disabled>${ico("download", 16)}<span>Tải PDF</span></button></div>
      <p class="meta">CSV mở được bằng Excel. PDF gồm thống kê lỗi, quyết định, người duyệt và kết luận SPC của lô.</p></section>`);
    const lp = $(".page-lead", el); (lp || el).after(card);
    api("/api/stats/batches").then(b => {
      const L = (b.batches || []).map(x => x.batch_id), sel = $("#rpLot", card);
      sel.innerHTML = L.length ? L.map(x => `<option>${esc(x)}</option>`).join("") : `<option value="">Chưa có lô nào</option>`;
      $("#rpCsv", card).disabled = $("#rpPdf", card).disabled = !L.length;
    }).catch(() => { $("#rpLot", card).innerHTML = `<option value="">Không tải được danh sách lô</option>`; });
    const go = (ext) => async e => { const lot = $("#rpLot", card).value; if (!lot) return; const b = e.currentTarget; M.busy(b, true); await download(`/api/lots/${encodeURIComponent(lot)}/report.${ext}`, `bao-cao-${lot}.${ext}`); M.busy(b, false); };
    $("#rpCsv", card).onclick = go("csv"); $("#rpPdf", card).onclick = go("pdf");
    return r;
  };

  /* ---------- nhật ký kiểm toán ---------- */
  async function renderAudit(el) {
    el.append(h(`<div class="audit-wrap"><form class="card row" id="auF"><label class="lbl">Người thực hiện<select name="user"><option value="">Tất cả</option></select></label>
      <label class="lbl">Hành động<select name="action"><option value="">Tất cả</option></select></label>
      <label class="lbl">Tìm chữ<input name="q" placeholder="mã lô, tên ngưỡng…"></label>
      <label class="lbl">Từ ngày<input type="date" name="date_from"></label><label class="lbl">Đến ngày<input type="date" name="date_to"></label>
      <button class="btn primary" type="submit"><span>Lọc</span></button><button class="btn" type="button" id="auX">${ico("download", 16)}<span>Tải CSV</span></button></form>
      <section class="card"><div id="auL">${skRows(5)}</div><div class="row" style="margin-top:12px"><button class="btn hidden" id="auM"><span>Tải thêm</span></button><span class="meta" id="auC"></span></div></section></div>`));
    const form = $("#auF", el); let cursor = null, filled = false;
    const qs = (withCursor) => { const q = new URLSearchParams(); new FormData(form).forEach((v, k) => { if (String(v).trim()) q.set(k, String(v).trim()); }); if (withCursor && cursor) q.set("cursor", cursor); return q; };
    const fmtVal = v => v == null || v === "" ? "–" : (typeof v === "object" ? JSON.stringify(v) : String(v));
    async function load(reset) {
      const box = $("#auL", el); if (reset) { cursor = null; box.innerHTML = skRows(5); }
      try {
        const r = await api("/api/audit/log?limit=50&" + qs(true));
        if (!filled) {
          filled = true;
          (r.users || []).forEach(u => form.user.append(new Option(u, u))); (r.actions || []).forEach(a => form.action.append(new Option(a.label || a.action, a.action)));
        }
        if (reset) box.innerHTML = r.items.length ? `<div class="tbl-wrap"><table class="audit"><thead><tr><th>Thời gian</th><th>Người thực hiện</th><th>Hành động</th><th>Nội dung</th></tr></thead><tbody></tbody></table></div>`
          : `<div class="empty"><b>Chưa có bản ghi nào khớp.</b><br>Mỗi lần duyệt ảnh, đổi cài đặt hoặc duyệt kế hoạch sẽ được ghi ở đây. Thử bỏ bớt bộ lọc.</div>`;
        const tb = $("tbody", box);
        if (tb) r.items.forEach(it => {
          const hasD = it.old != null || it.new != null;
          tb.insertAdjacentHTML("beforeend", `<tr><td class="nw">${esc(fmtTime(it.at))}</td><td>${esc(it.user_name || it.user)}</td><td>${esc(it.action_label || it.action)}</td>
            <td>${esc(it.summary || it.target || "")}${hasD ? `<details class="more"><summary>Xem chi tiết</summary><div class="meta">Mục tiêu: ${esc(fmtVal(it.target))}<br>Trước: ${esc(fmtVal(it.old))}<br>Sau: ${esc(fmtVal(it.new))}</div></details>` : ""}</td></tr>`);
        });
        cursor = r.next_cursor; $("#auM", el).classList.toggle("hidden", !cursor); $("#auC", el).textContent = `${nf(r.total)} bản ghi khớp bộ lọc`;
      } catch (e) { box.innerHTML = `<div class="empty"><b>Không tải được nhật ký.</b><br>${esc(e.message)}. Thử lại sau ít phút.</div>`; }
    }
    form.onsubmit = e => { e.preventDefault(); load(true); };
    $("#auM", el).onclick = () => load(false);
    $("#auX", el).onclick = e => { const b = e.currentTarget; M.busy(b, true); download("/api/audit/export.csv?" + qs(false), "nhat-ky-kiem-toan.csv").finally(() => M.busy(b, false)); };
    load(true);
  }

  /* ---------- Về hệ thống ---------- */
  async function renderAbout(el) {
    const box = h(`<div class="about">${skRows(4)}</div>`); el.append(box);
    let a = null; try { a = await api("/api/about"); } catch {}
    const m = a?.model || {}, ev = a?.eval, cl = (m.classes || []).map(c => c.label_vi || CLASS_VI[c.cls] || c.cls);
    const evHtml = ev && typeof ev === "object" ? `<ul class="plain">${Object.entries(ev).filter(([, v]) => typeof v === "number" || typeof v === "string").map(([k, v]) => `<li><b>${esc(k)}</b>: ${esc(typeof v === "number" ? +v.toFixed(3) : v)}</li>`).join("")}</ul>` : `<p class="meta">Chưa có số đo đánh giá mô hình được lưu.</p>`;
    box.innerHTML = `
      <section class="card"><h3>Hệ thống làm gì</h3><p>CellGuard QC kiểm tra chất lượng bề mặt cell pin pouch cho pin xe điện (tham chiếu định dạng cell của Nissan LEAF). Hệ thống nhận ảnh từ trạm, khoanh vùng vết móp, xước, gấp nếp và nhiễm bẩn, rồi đề xuất đạt hay không đạt.</p>
        <ol class="steps3"><li><b>Phát hiện</b>Mô hình thị giác máy tính tìm và khoanh vùng lỗi.</li><li><b>Quyết định</b>Luật cố định theo ngưỡng tin cậy và mức nghiêm trọng, không do AI ngôn ngữ quyết định.</li><li><b>Duyệt</b>Ảnh mơ hồ hoặc lỗi nặng chuyển Trưởng QC duyệt trước khi loại bỏ.</li></ol></section>
      <section class="card"><h3>Mô hình nhận diện</h3><p>${a ? `Tệp <b>${esc(m.file || "chưa nạp")}</b>${m.loaded_at ? `, nạp lúc ${esc(fmtTime(m.loaded_at))}` : ""}. Nhận diện: ${cl.length ? cl.map(esc).join(", ") : "chưa rõ"}.` : "Không lấy được thông tin từ máy chủ."}</p>
        <details class="more"><summary>Xem số đo đánh giá</summary>${evHtml}</details></section>
      <section class="card"><h3>Lộ trình: model mở chạy nội bộ <span class="badge" style="margin-left:8px;background:var(--accent,#2563eb)">Sắp ra mắt</span></h3><p>Hướng phát triển tiếp theo: dùng model mã nguồn mở chạy ngay trong nhà máy, tinh chỉnh bằng dữ liệu riêng của công ty. Hệ thống đã được thiết kế để cắm vào, nhưng phần này <b>chưa triển khai</b>.</p>
        <ol class="steps3"><li><b>Giai đoạn 1 · Đang dùng</b>Trợ lý AI qua API.</li><li><b>Giai đoạn 2 · Sắp ra mắt</b>Model mở chạy trong mạng nhà máy. Đã cấu hình được, chưa chạy thực tế.</li><li><b>Giai đoạn 3 · Sắp ra mắt</b>Tinh chỉnh (LoRA) bằng dữ liệu riêng. Cần GPU và bộ dữ liệu mẫu.</li></ol></section>
      <section class="card"><h3>Dữ liệu và giấy phép</h3><p>Mô hình được huấn luyện trên bộ ảnh công khai <b>BatterySurAD</b> (giấy phép CC BY 4.0). Ảnh và mô hình <b>không</b> do Nissan cung cấp và không phải ảnh từ xe Nissan.</p>
        <p>Dữ liệu vận hành (lô, ca, máy, rung động, vật tư, kế hoạch) là <b>kịch bản mô phỏng</b>, không lấy từ nhà máy thật. ${esc(a?.data_note || "")}</p>
        ${a?.counts ? `<p class="meta">Hiện có ${nf(a.counts.inspections)} lượt kiểm tra trong ${nf(a.counts.lots)} lô.</p>` : ""}</section>
      <section class="card"><h3>Ai tính gì</h3><p>Lịch chuyền, tồn kho vật tư, ngưỡng SPC và cảnh báo rung động do bộ giải và thuật toán xác định tính. AI ngôn ngữ (${a?.llm?.enabled ? "đang bật" : "chưa cấu hình, dùng lời giải thích viết sẵn"}) chỉ giải thích và tóm tắt, không quyết định đạt/không đạt.</p></section>
      ${(a?.limits || []).length ? `<section class="card"><h3>Giới hạn cần biết</h3><ul class="plain">${a.limits.map(x => `<li>${esc(x)}</li>`).join("")}</ul></section>` : ""}
      <section class="card"><h3>Nguồn tham chiếu</h3><ul class="plain"><li>Nissan: "The battery cell is laminated" – <a href="https://www.nissan-global.com/EN/INNOVATION/TECHNOLOGY/ARCHIVE/LI_ION_EV" target="_blank" rel="noopener">nissan-global.com</a></li>
        <li>Số liệu cell LEAF thế hệ 1 (nguồn bên thứ ba, cần kiểm lại) – <a href="https://www.batterydesign.net/2010-nissan-leaf/" target="_blank" rel="noopener">batterydesign.net</a></li>
        <li>Mô hình 3D chỉ để minh họa: ảnh thật dán lên một tấm cell dựng sẵn, không phải dựng lại 3D từ ảnh.</li></ul>
        ${a ? `<p class="meta">Phiên bản ${esc(a.version || "")} · ${esc(a.built || "")}${a.stack ? " · " + a.stack.map(esc).join(", ") : ""}</p>` : ""}</section>`;
    M.stagger(box);
  }

  /* ---------- menu người dùng ---------- */
  async function buildUserMenu() {
    const host = $("#userMenu"); if (!host || !Q.S) return;
    let prof = null; try { prof = await api("/api/me/profile"); } catch {}
    const name = prof?.name || Q.S.name || Q.S.username, role = prof?.role_label || SAFE_ROLE(Q.S.role);
    const ini = (prof?.initials || name[0] || "?").toUpperCase();
    host.innerHTML = `<button class="um-btn" aria-haspopup="menu" aria-expanded="false"><span class="avatar">${esc(ini)}</span><span class="um-t"><b>${esc(name)}</b><small>${name === role ? "" : esc(role)}</small></span><span class="chev">${ico("chev", 14)}</span></button>
      <div class="um-pop" role="menu" hidden><div class="um-head"><b>${esc(name)}</b><span>${esc(role)}</span>${prof?.today ? `<small>Hôm nay: ${nf(prof.today.inspections)} lượt kiểm tra${isLead() ? `, ${nf(prof.today.reviews)} lượt duyệt` : ""}</small>` : ""}</div>
        ${(prof?.permissions || []).length ? `<details class="more um-perm"><summary>Bạn được phép</summary><ul>${prof.permissions.map(p => `<li>${esc(p)}</li>`).join("")}</ul></details>` : ""}
        <button role="menuitem" data-um="tour">${ico("about", 16)}<span>Xem lại hướng dẫn</span></button>
        <button role="menuitem" data-um="about">${ico("about", 16)}<span>Về hệ thống</span></button>
        <button role="menuitem" data-um="out">${ico("logout", 16)}<span>Đăng xuất</span></button></div>`;
    const btn = $(".um-btn", host), pop = $(".um-pop", host);
    const close = () => { pop.hidden = true; btn.setAttribute("aria-expanded", "false"); };
    btn.onclick = e => { e.stopPropagation(); pop.hidden = !pop.hidden; btn.setAttribute("aria-expanded", String(!pop.hidden)); };
    pop.onclick = e => { const b = e.target.closest("[data-um]"); if (!b) return; close();
      if (b.dataset.um === "out") logout(); else if (b.dataset.um === "about") Q.open("about"); else startTour(true); };
    document.addEventListener("click", e => { if (!host.contains(e.target)) close(); });
    document.addEventListener("keydown", e => { if (e.key === "Escape") close(); });
  }

  /* ---------- hướng dẫn 3 bước ---------- */
  const TOURS = {
    worker: [["Chọn ảnh pin", "Vào \"Kiểm tra ảnh pin\" rồi chọn ảnh cell chụp tại trạm. Chọn được nhiều ảnh một lúc."],
      ["Xem kết quả", "Hệ thống khoanh vùng chỗ lỗi và báo Đạt hoặc Không đạt, kèm lý do bằng tiếng Việt."],
      ["Ca nghi ngờ", "Nếu hệ thống chưa chắc, ảnh tự chuyển cho Trưởng QC duyệt. Bạn không cần tự quyết định. Cần hỏi gì, bấm nút chat ở góc phải."]],
    lead: [["Việc hôm nay", "Trang chủ liệt kê ảnh chờ duyệt, cảnh báo chất lượng và máy cần bảo trì. Bấm một dòng để tới nơi xử lý."],
      ["Duyệt ca nghi ngờ", "Mở \"Ảnh cần duyệt\", xem ảnh và chọn chấp nhận hoặc loại bỏ. Ảnh chỉ bị loại sau khi bạn duyệt."],
      ["Tìm nguyên nhân", "Khi một lô nhiều lỗi, mở \"Phân tích nâng cao\" để xem SPC, bảo trì, truy vết và lập lịch. Trợ lý chat ở góc phải giải thích bằng tiếng Việt."]]
  };
  const tourKey = () => "qc_tour_done_" + (Q.S?.username || "");
  function startTour(force) {
    if (!Q.S || $(".tour")) return;
    if (!force && localStorage.getItem(tourKey())) return;
    const steps = TOURS[isLead() ? "lead" : "worker"]; let i = 0;
    const ov = h(`<div class="tour" role="dialog" aria-modal="true" aria-labelledby="tourT"><div class="tour-card"></div></div>`), card = $(".tour-card", ov);
    const done = () => { localStorage.setItem(tourKey(), "1"); ov.classList.add("out"); setTimeout(() => ov.remove(), 200); document.removeEventListener("keydown", key); };
    const key = e => { if (e.key === "Escape") done(); };
    const draw = () => {
      const s = steps[i], last = i === steps.length - 1;
      card.innerHTML = `<div class="tour-dots">${steps.map((_, k) => `<i class="${k === i ? "on" : ""}"></i>`).join("")}</div><small>Bước ${i + 1} trên ${steps.length}</small>
        <h2 id="tourT">${esc(s[0])}</h2><p>${esc(s[1])}</p>
        <div class="row"><button class="btn ghost" data-t="skip"><span>Bỏ qua</span></button><span class="grow"></span>${i ? `<button class="btn" data-t="back"><span>Quay lại</span></button>` : ""}<button class="btn primary" data-t="next"><span>${last ? "Bắt đầu dùng" : "Tiếp"}</span></button></div>`;
      $("[data-t=next]", card).focus();
    };
    card.onclick = e => { const t = e.target.closest("[data-t]")?.dataset.t; if (!t) return;
      if (t === "skip") done(); else if (t === "back") { i--; draw(); } else if (i === steps.length - 1) done(); else { i++; draw(); } };
    document.addEventListener("keydown", key); document.body.append(ov); draw();
  }
  $("#helpBtn")?.addEventListener("click", () => startTour(true));

  /* ---------- khởi động theo phiên ---------- */
  document.addEventListener("qc:config", () => {
    updateChip(); buildUserMenu();
    if (isLead()) { /* thêm dấu chấm cảnh báo ở nhóm nâng cao khi có cảnh báo mới */ }
    setTimeout(() => startTour(false), 900);
  });
  document.addEventListener("qc:logout", () => { $("#userMenu").innerHTML = ""; $(".tour")?.remove(); });
  // nút đăng nhập ở landing
  document.title = "CellGuard QC – Kiểm tra chất lượng bề mặt cell pin pouch";
})();

/* ---------- quản trị ẩn: bấm liên tiếp 10 lần vào logo ---------- */
(() => {
  let n = 0, last = 0;
  document.addEventListener("click", e => {
    if (!e.target.closest("#sidebar .brand")) return;
    const now = Date.now(); n = now - last > 1500 ? 1 : n + 1; last = now;
    if (n < 10) return; n = 0;
    const on = sessionStorage.getItem("qc_admin") !== "1";
    on ? sessionStorage.setItem("qc_admin", "1") : sessionStorage.removeItem("qc_admin");
    window.buildNav(); window.QC.refreshCounts?.();
    if (on) window.QC.open("settings"); else if (document.querySelector('[data-page="settings"]')) window.QC.open("home");
    M.toast(on ? "Đã mở quản trị" : "Đã ẩn quản trị", "", on ? "ok" : "info", 2500);
  });
})();
