/* motion.js – tiện ích chuyển động dùng chung (global window.M) */
(() => {
  const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = ms => new Promise(r => setTimeout(r, RM ? 0 : ms));

  // ----- chuyển view: landing | login | app -----
  let current = "landing";
  async function showView(name, {instant = false} = {}) {
    if (name === current && !instant) return;
    const from = document.getElementById(current), to = document.getElementById(name);
    if (from && !instant && from !== to) { from.classList.add("leaving"); await wait(420); }
    if (from && from !== to) { from.hidden = true; from.classList.remove("leaving"); }
    document.body.className = document.body.className.replace(/\bview-\w+/g, "").trim() + " view-" + name;
    to.hidden = false; to.classList.add("entering");
    void to.offsetWidth;
    requestAnimationFrame(() => requestAnimationFrame(() => to.classList.remove("entering")));
    current = name; window.scrollTo({top: 0});
    document.dispatchEvent(new CustomEvent("viewchange", {detail: name}));
  }

  // ----- reveal khi cuộn -----
  const io = "IntersectionObserver" in window ? new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }), {threshold: .15}) : null;
  function observe(root = document) {
    root.querySelectorAll(".fx-up:not(.in)").forEach((el, i) => {
      el.style.setProperty("--sd", (i % 6) * 0.07 + "s");
      io ? io.observe(el) : el.classList.add("in");
    });
  }

  // ----- stagger: gán --i cho con -----
  function stagger(el) { [...el.children].forEach((c, i) => c.style.setProperty("--i", Math.min(i, 7))); el.classList.add("stagger"); return el; }

  // ----- count-up -----
  function countUp(el, to, {dur = 900, dec = 0, suffix = ""} = {}) {
    to = Number(to) || 0;
    if (RM) { el.textContent = to.toFixed(dec) + suffix; return; }
    const t0 = performance.now();
    const step = t => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = (to * e).toFixed(dec) + suffix;
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  function countAll(root) {
    root.querySelectorAll("[data-count]").forEach(el => countUp(el, el.dataset.count, {dec: +(el.dataset.dec || 0), suffix: el.dataset.suffix || ""}));
  }

  // ----- toast -----
  function toast(title, body = "", kind = "info", ms = 3200) {
    const box = document.getElementById("toasts"); if (!box) return;
    const cut = (s, n) => s.length > n ? s.slice(0, n - 1) + "…" : s;
    title = cut(String(title || ""), 60); body = cut(String(body || ""), 100);
    [...box.children].forEach(o => { if (o.dataset.k === title + body) o.remove(); });   // không lặp
    while (box.children.length >= 2) box.firstElementChild.remove();                     // tối đa 2 cái
    const t = document.createElement("div"); t.className = "toast " + kind; t.dataset.k = title + body;
    t.innerHTML = `<b></b>${body ? "<span></span>" : ""}<i class="x" aria-label="Đóng">×</i>`;
    t.firstChild.textContent = title; if (body) t.querySelector("span").textContent = body;
    box.append(t);
    const close = () => { t.classList.add("out"); setTimeout(() => t.remove(), 320); };
    t.onclick = close; setTimeout(close, Math.min(ms, 4500));
  }

  // ----- typewriter: hàng đợi ký tự, gõ đều bằng rAF -----
  class Typer {
    constructor(el, {perFrame = 2, caret = true, onTick} = {}) {
      this.el = el; this.q = ""; this.perFrame = perFrame; this.onTick = onTick; this.done = false; this.text = "";
      this.node = document.createTextNode(""); el.append(this.node);
      if (caret) { this.caret = document.createElement("span"); this.caret.className = "caret"; el.append(this.caret); }
      this._loop = this._loop.bind(this); this.raf = requestAnimationFrame(this._loop); this._resolve = null;
      this.finished = new Promise(r => this._resolve = r);
    }
    push(s) { this.q += s; }
    end() { this.done = true; }
    flush() { this.text += this.q; this.node.data = this.text; this.q = ""; }
    _loop() {
      if (this.q.length) {
        const n = RM ? this.q.length : Math.max(this.perFrame, Math.ceil(this.q.length / 40)); // bắt kịp khi tồn đọng
        this.text += this.q.slice(0, n); this.q = this.q.slice(n); this.node.data = this.text; this.onTick?.();
      }
      if (this.done && !this.q.length) { this.caret?.remove(); this._resolve(this.text); return; }
      this.raf = requestAnimationFrame(this._loop);
    }
    stop() { cancelAnimationFrame(this.raf); this.flush(); this.caret?.remove(); this._resolve(this.text); }
  }
  // gõ một chuỗi có sẵn, theo cụm 2–4 ký tự
  function typeText(el, text, opts) {
    const t = new Typer(el, opts); t.push(text); t.end(); return t.finished;
  }

  // ----- button loading -----
  function busy(btn, on, label) {
    if (!btn) return;
    if (!btn.querySelector("span")) btn.innerHTML = `<span>${btn.innerHTML}</span>`;
    btn.classList.toggle("loading", on); btn.disabled = on;
    if (label) btn.querySelector("span").textContent = label;
  }

  function shake(el) { el.classList.remove("shake"); void el.offsetWidth; el.classList.add("shake"); }

  window.M = {RM, wait, showView, observe, stagger, countUp, countAll, toast, Typer, typeText, busy, shake,
    get view() { return current; }};
})();
