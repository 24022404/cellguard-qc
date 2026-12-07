/* chat.js – trợ lý QC: typing indicator → chữ chạy dần (SSE từ /api/chat), hàng đợi ký tự, nút Dừng */
(() => {
const {sseFetch, $, esc} = window.QC;
const fab = $("#chatFab"), panel = $("#chatPanel"), log = $("#chatLog"), form = $("#chatForm"), input = $("#chatInput"), send = $("#chatSend");
const CHIPS = ["Tình hình lô hôm nay?", "Lỗi nào nhiều nhất ca này?", "Máy nào cần bảo trì?", "SOP xử lý vết móp?"];
let hist = JSON.parse(sessionStorage.getItem("qc_chat") || "[]");   // [{role, text, src?}]
let ctrl = null, typer = null;
const save = () => sessionStorage.setItem("qc_chat", JSON.stringify(hist.slice(-30)));
const scroll = () => { log.scrollTop = log.scrollHeight; };

function bubble(role, text = "", src = "") {
  const b = document.createElement("div"); b.className = "msg " + (role === "user" ? "user" : "bot");
  b.textContent = text; if (src) b.append(srcEl(src)); log.append(b); scroll(); return b;
}
function srcEl(src) { const s = document.createElement("span"); s.className = "src"; s.textContent = src; return s; }
function greet() {
  log.innerHTML = "";
  if (!hist.length) {
    const b = bubble("bot", ""); M.typeText(b, `Xin chào ${window.QC.S?.name || ""}! Mình là trợ lý QC. Mình trả lời từ dữ liệu thật trong hệ thống (lô, lỗi, cảnh báo, bảo trì, lịch sản xuất, SOP/FMEA). Quyết định PASS/FAIL do luật và Trưởng QC duyệt, mình không thay đổi được.`, {perFrame: 3, onTick: scroll});
  } else hist.forEach(m => bubble(m.role, m.text, m.src));
}
function chips() {
  const box = $("#chatChips"); box.innerHTML = "";
  CHIPS.forEach(c => { const b = document.createElement("button"); b.type = "button"; b.textContent = c; b.onclick = () => ask(c); box.append(b); });
}
function open() {
  panel.hidden = false; panel.classList.add("closed"); void panel.offsetWidth; panel.classList.remove("closed");
  if (!log.children.length) { greet(); chips(); }
  setTimeout(() => input.focus(), 250);
}
function close() { panel.classList.add("closed"); setTimeout(() => { panel.hidden = true; }, 300); }
fab.onclick = () => panel.hidden ? open() : close();
$("#chatClose").onclick = close;
$("#chatClear").onclick = () => { stop(); hist = []; save(); greet(); };
document.addEventListener("qc:logout", () => { stop(); hist = []; log.innerHTML = ""; });

input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(110, input.scrollHeight) + "px"; });
input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
form.onsubmit = e => { e.preventDefault(); if (ctrl) return stop(); const t = input.value.trim(); if (t) ask(t); };

function setBusy(on) { send.textContent = on ? "Dừng" : "Gửi"; send.classList.toggle("fail", on); send.classList.toggle("primary", !on); }
function stop() { ctrl?.abort(); }

async function ask(text) {
  if (ctrl) return;
  input.value = ""; input.style.height = "auto";
  bubble("user", text);
  const history = hist.slice(-10).map(m => ({role: m.role === "user" ? "user" : "assistant", text: m.text}));
  hist.push({role: "user", text}); save();
  const b = bubble("bot"); b.innerHTML = `<span class="typing"><i></i><i></i><i></i></span>`;
  ctrl = new AbortController(); setBusy(true);
  let meta = null, started = false, errMsg = "", steps = null; const stepEl = {};
  const TOOL_VI = {batch_stats: "thống kê lô", defect_trend: "xu hướng lỗi theo ca", spc_alerts: "cảnh báo SPC", vibration_status: "rung động / FFT máy",
    trace_batch: "truy vết lô hàng", plan_status: "kế hoạch & vật tư BOM", schedule_whatif: "chạy thử bộ giải lập lịch", search_sop: "tra SOP/FMEA",
    get_inspection: "xem kết quả ảnh đã kiểm", review_queue: "hàng chờ duyệt"};
  const onTool = ev => {
    if (!steps) { steps = document.createElement("div"); steps.className = "msg bot toolsteps"; log.insertBefore(steps, b); }
    if (ev.type === "tool") {
      const d = document.createElement("div"); d.className = "toolstep run";
      d.innerHTML = `<span class="dot"></span><b>Đang gọi công cụ:</b> ${esc(TOOL_VI[ev.name] || ev.name)}${ev.args && Object.keys(ev.args).length ? ` <code>${esc(Object.values(ev.args).map(v => typeof v === "object" ? JSON.stringify(v) : v).join(", ").slice(0, 60))}</code>` : ""}`;
      stepEl[ev.step + ev.name] = d; steps.append(d);
    } else {
      const d = stepEl[ev.step + ev.name]; if (!d) return; d.classList.remove("run"); d.classList.add("ok");
      const r = document.createElement("div"); r.className = "res"; r.textContent = ev.summary; d.append(r); d.onclick = () => d.classList.toggle("open");
    }
    scroll();
  };
  const startTyping = () => { if (started) return; started = true; b.innerHTML = ""; typer = new M.Typer(b, {perFrame: 2, onTick: scroll}); };
  try {
    await sseFetch("/api/chat", {method: "POST", signal: ctrl.signal, headers: {"Content-Type": "application/json"}, body: JSON.stringify({message: text, history})}, ev => {
      if (ev.type === "meta") meta = ev;
      else if (ev.type === "tool" || ev.type === "tool_result") onTool(ev);
      else if (ev.type === "delta") { startTyping(); typer.push(ev.text || ""); }
      else if (ev.type === "error") errMsg = ev.message || "lỗi";
      else if (ev.type === "whole") {   // máy chủ không stream: gõ chữ theo cụm
        let t = ev.data; try { const j = JSON.parse(ev.data); t = j.text || j.answer || j.reply || ev.data; } catch {}
        startTyping(); typer.push(t);
      }
    });
    if (!started) { startTyping(); typer.push(errMsg ? "Xin lỗi, có lỗi: " + errMsg : "(không có nội dung)"); }
    typer.end(); const out = await typer.finished;
    const src = meta ? `${meta.llm ? "Trợ lý AI CellGuard" : "theo luật"}${(meta.sources || []).length ? " · nguồn: " + meta.sources.join(", ") : ""}` : "";
    if (src) b.append(srcEl(src));
    hist.push({role: "assistant", text: out, src}); save();
  } catch (e) {
    if (e.name === "AbortError") {
      if (typer && started) { typer.stop(); const t = typer.text + " …(đã dừng)"; b.textContent = t; hist.push({role: "assistant", text: t}); save(); }
      else b.textContent = "(đã dừng)";
    } else {
      typer?.stop(); b.classList.add("err");
      b.textContent = "Không kết nối được trợ lý: " + (e.message || e) + " ";
      const r = document.createElement("div"); r.className = "msg-actions";
      const rb = document.createElement("button"); rb.textContent = "Thử lại"; rb.onclick = () => { b.remove(); hist.pop(); save(); log.lastElementChild?.remove(); ask(text); };
      r.append(rb); b.append(r);
    }
  }
  typer = null; ctrl = null; setBusy(false); scroll();
}
window.QCChat = {open, ask};
})();
