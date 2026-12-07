/* Theme sáng/tối, thuật ngữ (kèm giải thích tiếng Việt), trang Thuật ngữ */
(function () {
  const GL = [
    ["SPC", "Theo dõi biến động chất lượng", "Statistical Process Control: vẽ tỉ lệ lỗi theo thời gian và báo khi vượt giới hạn, để phát hiện quy trình lệch sớm.", "Dùng p-chart và quy tắc Western Electric trong trang SPC & cảnh báo."],
    ["p-chart", "biểu đồ tỉ lệ lỗi", "Biểu đồ theo dõi phần trăm sản phẩm lỗi của từng lô, kèm đường giới hạn trên và dưới.", ""],
    ["UCL", "giới hạn kiểm soát trên", "Mức tối đa bình thường của tỉ lệ lỗi. Vượt qua đường này nghĩa là quy trình có dấu hiệu bất thường.", "Tính bằng công thức p̄ + 3σ."],
    ["LCL", "giới hạn kiểm soát dưới", "Mức tối thiểu bình thường. Thấp hơn nhiều khi có thể do kiểm sót lỗi hoặc đo sai.", ""],
    ["FFT", "phân tích tần số rung động", "Biến tín hiệu rung của máy thành phổ tần số. Đỉnh ở tần số đặc trưng cho biết vòng bi hay trục đang hỏng.", "Dùng cho trang Bảo trì."],
    ["HITL", "người duyệt trước khi loại bỏ", "Human-in-the-loop: ảnh mơ hồ hoặc lỗi nghiêm trọng phải được Trưởng QC xem trước khi trạm loại sản phẩm.", ""],
    ["RCA", "tìm nguyên nhân gốc", "Root Cause Analysis: lần ngược từ lỗi đến nguyên nhân thật sự (lô vật tư, máy, ca làm việc).", ""],
    ["5-Whys", "hỏi \"vì sao\" năm lần", "Hỏi liên tiếp vì sao cho tới khi tới nguyên nhân gốc thay vì dừng ở triệu chứng.", ""],
    ["Ishikawa", "sơ đồ xương cá", "Sơ đồ nhóm nguyên nhân theo con người, máy, vật liệu, phương pháp, môi trường.", ""],
    ["BOM", "định mức vật tư", "Bill of Materials: danh sách vật tư và số lượng cần cho mỗi sản phẩm.", ""],
    ["OR-Tools", "bộ giải tối ưu của Google", "Thư viện toán học tính lịch chuyền tối ưu. Kết quả do thuật toán tính, không phải do AI đoán.", ""],
    ["CP-SAT", "bộ giải ràng buộc", "Bộ giải trong OR-Tools: tìm lịch thỏa mọi ràng buộc (máy, tồn kho, hạn giao) và tối ưu mục tiêu.", ""],
    ["FMEA", "phân tích dạng lỗi và ảnh hưởng", "Bảng liệt kê từng dạng lỗi, mức nghiêm trọng, nguyên nhân và hành động xử lý.", "Xem docs/fmea_pouch.csv."],
    ["SOP", "quy trình thao tác chuẩn", "Tài liệu quy định cách kiểm tra và xử lý, agent đối chiếu khi giải thích quyết định.", "Xem docs/sop_pouch_qc.md."],
    ["YOLOv8-seg", "mô hình nhận diện lỗi", "Mạng nơ-ron tìm và khoanh vùng lỗi trên ảnh, trả về vị trí, loại lỗi và độ tin cậy.", ""],
    ["Western Electric", "quy tắc điểm bất thường", "Bộ quy tắc phát hiện lệch dần, ví dụ 8 điểm liên tiếp cùng một phía đường trung bình.", ""],
    ["PASS/FAIL", "đạt / không đạt", "Kết quả cuối của trạm. Do luật cố định tính theo ngưỡng và mức nghiêm trọng, không do LLM quyết định.", ""],
    ["LLM", "mô hình ngôn ngữ", "AI viết lời giải thích bằng tiếng Việt. Không tính số và không quyết định PASS/FAIL.", ""]
  ];
  const MAP = {}; GL.forEach(g => MAP[g[0]] = g);
  const RE = /(?<![\w\-])(SPC|p-chart|UCL|LCL|FFT|HITL|RCA|5-Whys|Ishikawa|BOM|OR-Tools|CP-SAT|FMEA|SOP|YOLOv8-seg|Western Electric|PASS\/FAIL|LLM)(?![\w\-])/g;
  const SKIP = new Set(["BUTTON", "TEXTAREA", "INPUT", "SELECT", "SCRIPT", "STYLE", "CANVAS", "SVG", "ABBR", "PRE", "H1", "OPTION", "TITLE", "LABEL"]);
  const seen = new WeakMap();
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  function annotate(root) {
    if (!root || root.nodeType !== 1) return;
    const scope = root.closest("#pages > *, #landing, #login") || root;
    let set = seen.get(scope); if (!set) { set = new Set(); seen.set(scope, set); }
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {acceptNode(n) {
      if (!n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
      for (let p = n.parentNode; p && p !== document.body; p = p.parentNode) {
        if (SKIP.has(p.nodeName.toUpperCase()) || p.id === "chatLog" || p.id === "tabs" || p.classList?.contains("gl-page")) return NodeFilter.FILTER_REJECT;
      }
      RE.lastIndex = 0; return RE.test(n.nodeValue) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
    }});
    const nodes = []; while (w.nextNode()) nodes.push(w.currentNode);
    nodes.forEach(n => {
      RE.lastIndex = 0;
      const html = esc(n.nodeValue).replace(RE, (m) => {
        const g = MAP[m]; if (!g) return m;
        const first = !set.has(m); set.add(m);
        return `<abbr class="gl" tabindex="0" data-tip="${esc(g[2])}">${m}${first ? ` <span class="gl-vi">(${esc(g[1])})</span>` : ""}<i class="gl-q" aria-hidden="true">?</i></abbr>`;
      });
      const span = document.createElement("span"); span.innerHTML = html;
      n.replaceWith(...span.childNodes);
    });
  }
  let pend = new Set(), tm = 0;
  const mo = new MutationObserver(ms => {
    ms.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1 && n.nodeName !== "ABBR") pend.add(n); }));
    if (!tm) tm = setTimeout(() => { tm = 0; mo.disconnect(); pend.forEach(annotate); pend.clear(); start(); }, 60);
  });
  function start() { mo.observe(document.body, {childList: true, subtree: true}); }

  // ---- theme ----
  function setTheme(t, persist) {
    document.documentElement.setAttribute("data-theme", t);
    if (persist) try { localStorage.setItem("qc_theme", t); } catch (e) {}
    document.querySelectorAll(".theme-btn").forEach(b => {
      b.innerHTML = window.icon(t === "light" ? "moon" : "sun", 16) + `<span>${t === "light" ? "Tối" : "Sáng"}</span>`;
      b.setAttribute("aria-label", t === "light" ? "Chuyển sang giao diện tối" : "Chuyển sang giao diện sáng");
    });
    if (window.Chart) { Chart.defaults.color = CV("muted"); Chart.defaults.borderColor = CV("line"); }
    window.dispatchEvent(new Event("themechange"));
    const act = document.querySelector("#app:not([hidden]) .tab-btn.active"); if (act && persist) act.click();
  }
  function mountButtons() {
    document.querySelectorAll("[data-themeslot]").forEach(s => {
      if (s.firstChild) return;
      const b = document.createElement("button"); b.type = "button"; b.className = "btn ghost sm theme-btn";
      b.onclick = () => setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light", true);
      s.append(b);
    });
    setTheme(document.documentElement.dataset.theme, false);
    document.querySelectorAll("[data-ic]").forEach(e => { e.innerHTML = icon(e.dataset.ic, 22); });
    const fi = document.getElementById("fabIco"); if (fi) fi.innerHTML = icon("chat", 24);
  }
  matchMedia("(prefers-color-scheme: light)").addEventListener?.("change", e => { try { if (localStorage.getItem("qc_theme")) return; } catch (x) {} setTheme(e.matches ? "light" : "dark", false); });

  // ---- trang Thuật ngữ ----
  if (window.QC) QC.page("glossary", {title: "Thuật ngữ", icon: "", sec: "Hệ thống", render(el) {
    el.classList.add("gl-page");
    el.innerHTML = `<div class="card"><h3>Thuật ngữ dùng trong hệ thống <small>${GL.length} mục</small></h3>
      <p class="hint">Giữ nguyên thuật ngữ kỹ thuật để đối chiếu tài liệu, kèm cách hiểu đơn giản.</p>
      <input class="gl-search" id="glQ" placeholder="Tìm thuật ngữ…" aria-label="Tìm thuật ngữ"><dl id="glList"></dl></div>`;
    const draw = q => { q = (q || "").toLowerCase();
      el.querySelector("#glList").innerHTML = GL.filter(g => !q || (g[0] + g[1] + g[2]).toLowerCase().includes(q)).map(g =>
        `<dt>${esc(g[0])}<small>${esc(g[1])}</small></dt><dd>${esc(g[2])}${g[3] ? `<span class="meta">${esc(g[3])}</span>` : ""}</dd>`).join("") || `<dd>Không có thuật ngữ khớp.</dd>`; };
    draw(); el.querySelector("#glQ").oninput = e => draw(e.target.value);
  }});

  mountButtons(); annotate(document.body); start();
})();
