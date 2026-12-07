/* cell3d.js – xem ảnh cell pin dưới dạng 3D MINH HỌA.
   Ảnh thật được dán lên mặt trước của một cell pouch dựng sẵn (viền nhôm, 2 tab, độ dày phóng đại).
   KHÔNG phải dựng lại 3D từ ảnh. Marker lỗi lấy từ kết quả mô hình (box/đa giác).
   Nhẹ: pixelRatio <= 1.5, ít đoạn cong, chỉ vẽ khi đang hiển thị, tự dọn tài nguyên khi đóng. */
const COLORS = {pouch_contamination: "#c084fc", pouch_dent: "#f87171", pouch_fold: "#fb923c", pouch_scratch: "#38bdf8"};

function webglOK() {
  try { const c = document.createElement("canvas");
        return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl"))); }
  catch { return false; }
}

function roundedRect(T, w, h, r) {
  const s = new T.Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y); return s;
}

/** Vẽ lớp phủ lỗi (đa giác/box) lên canvas 2D → texture trong suốt. */
function overlayCanvas(dets, W, H, crop) {
  crop = crop || {x0: 0, y0: 0, x1: W, y1: H};
  const cw = crop.x1 - crop.x0, ch = crop.y1 - crop.y0;
  const sc = Math.min(1, 1024 / Math.max(cw, ch));
  const c = document.createElement("canvas"); c.width = Math.round(cw * sc); c.height = Math.round(ch * sc);
  const g = c.getContext("2d"); g.scale(sc, sc); g.translate(-crop.x0, -crop.y0);
  const lw = Math.max(3, Math.max(cw, ch) / 200);
  dets.forEach(d => {
    const col = COLORS[d.cls] || "#facc15";
    g.strokeStyle = col; g.fillStyle = col; g.lineWidth = lw; g.shadowColor = col; g.shadowBlur = lw * 5;
    g.setLineDash(d.ambiguous ? [lw * 3, lw * 2] : []);
    if (d.polygon && d.polygon.length > 2) {
      g.beginPath(); d.polygon.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
      g.globalAlpha = 0.18; g.fill(); g.globalAlpha = 1; g.stroke(); g.stroke();
    } else { const [x1, y1, x2, y2] = d.box || [0, 0, 0, 0]; g.strokeRect(x1, y1, x2 - x1, y2 - y1); g.strokeRect(x1, y1, x2 - x1, y2 - y1); }
  });
  return c;
}

/** Tự tìm cell trong ảnh nền xám: khoảng cách màu so với nền, ngưỡng Otsu, thành phần liên thông lớn nhất.
 *  Trả về null nếu không chắc (khi đó dùng cả ảnh). Tab = đoạn hẹp ở hai đầu ngắn. */
function analyzeCell(img, W, H) {
  const S = 200, k = S / Math.max(W, H), w = Math.max(16, Math.round(W * k)), h = Math.max(16, Math.round(H * k));
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const g = c.getContext("2d", {willReadFrequently: true}); g.drawImage(img, 0, 0, w, h);
  const px = g.getImageData(0, 0, w, h).data, N = w * h;
  const med = a => { a.sort((x, y) => x - y); return a[a.length >> 1]; };
  const bg = [0, 1, 2].map(ch => { const v = []; for (let x = 0; x < w; x++) for (const y of [0, 1, h - 2, h - 1]) v.push(px[(y * w + x) * 4 + ch]);
    for (let y = 0; y < h; y++) for (const x of [0, 1, w - 2, w - 1]) v.push(px[(y * w + x) * 4 + ch]); return med(v); });
  const dist = new Float32Array(N), hist = new Array(256).fill(0);
  for (let i = 0; i < N; i++) { const d = Math.hypot(px[i * 4] - bg[0], px[i * 4 + 1] - bg[1], px[i * 4 + 2] - bg[2]); dist[i] = d; hist[Math.min(255, d | 0)]++; }
  let sum = 0; for (let i = 0; i < 256; i++) sum += i * hist[i];
  let wB = 0, sB = 0, best = -1, thr = 20;
  for (let t = 0; t < 256; t++) { wB += hist[t]; if (!wB) continue; const wF = N - wB; if (!wF) break; sB += t * hist[t];
    const mB = sB / wB, mF = (sum - sB) / wF, v = wB * wF * (mB - mF) ** 2; if (v > best) { best = v; thr = t; } }
  thr = Math.max(10, Math.min(60, thr));
  let m = new Uint8Array(N); for (let i = 0; i < N; i++) m[i] = dist[i] > thr ? 1 : 0;
  const d1 = new Uint8Array(N);   // giãn 1 px để nối viền mảnh
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) { const i = y * w + x; if (m[i] || m[i - 1] || m[i + 1] || m[i - w] || m[i + w]) d1[i] = 1; }
  const lab = new Int32Array(N); let bestL = 0, bestN = 0, L = 0; const q = new Int32Array(N);
  for (let s = 0; s < N; s++) { if (!d1[s] || lab[s]) continue; L++; let a = 0, b = 0; q[b++] = s; lab[s] = L;
    while (a < b) { const i = q[a++], x = i % w, y = (i / w) | 0;
      for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, y > 0 ? i - w : -1, y < h - 1 ? i + w : -1]) if (j >= 0 && d1[j] && !lab[j]) { lab[j] = L; q[b++] = j; } }
    if (b > bestN) { bestN = b; bestL = L; } }
  if (!bestL) return null;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let i = 0; i < N; i++) if (lab[i] === bestL) { const x = i % w, y = (i / w) | 0; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  const bwid = x1 - x0 + 1, bhei = y1 - y0 + 1, area = bwid * bhei / N;
  if (area < 0.04 || area > 0.92 || bestN / (bwid * bhei) < 0.4) return null;
  // hồ sơ theo trục dài
  const vert = bhei >= bwid, len = vert ? bhei : bwid, o0 = vert ? y0 : x0;
  const lo = new Array(len).fill(1e9), hi = new Array(len).fill(-1);
  for (let i = 0; i < N; i++) if (lab[i] === bestL) { const x = i % w, y = (i / w) | 0, t = (vert ? y : x) - o0, cr = vert ? x : y; if (cr < lo[t]) lo[t] = cr; if (cr > hi[t]) hi[t] = cr; }
  const wd = lo.map((v, t) => hi[t] < 0 ? 0 : hi[t] - v + 1);
  const mid = wd.slice(Math.floor(len * 0.3), Math.ceil(len * 0.7)).sort((a, b) => a - b), bodyW = mid[mid.length >> 1] || 1;
  const run = dir => { let n = 0; for (let t = 0; t < len * 0.25; t++) { const i = dir > 0 ? t : len - 1 - t; if (wd[i] < bodyW * 0.62) n++; else break; } return n; };
  const tabs = [], samp = (xa, ya, xb, yb) => { let r = 0, gg = 0, bb = 0, n = 0;
    for (let y = ya; y < yb; y++) for (let x = xa; x < xb; x++) { const i = (y * w + x) * 4; r += px[i]; gg += px[i + 1]; bb += px[i + 2]; n++; }
    n = n || 1; return "#" + [r, gg, bb].map(v => Math.round(v / n).toString(16).padStart(2, "0")).join(""); };
  let a0 = 0, a1 = len;
  [["start", run(1)], ["end", run(-1)]].forEach(([side, n]) => {
    if (n < Math.max(2, len * 0.015)) return;
    const ts = side === "start" ? 0 : len - n, te = ts + n;
    const rows = wd.slice(ts, te).filter(v => v > 0).sort((a, b) => a - b), tw = rows[rows.length >> 1] || 0;
    let cs = 0, cn = 0; for (let t = ts; t < te; t++) if (hi[t] >= 0) { cs += (lo[t] + hi[t]) / 2; cn++; }
    if (!cn || tw < 3) return;
    const center = cs / cn, bodyCenter = 0; // đổi sang tọa độ quanh tâm thân
    tabs.push({side, len: n / k, width: tw / k, center, _c: center, _t: [ts, te]});
    if (side === "start") a0 = te; else a1 = ts;
  });
  // tâm cross của thân
  let bcs = 0, bcn = 0; for (let t = a0; t < a1; t++) if (hi[t] >= 0) { bcs += (lo[t] + hi[t]) / 2; bcn++; }
  const bc = bcn ? bcs / bcn : (vert ? (x0 + x1) / 2 : (y0 + y1) / 2);
  tabs.forEach(tb => { const [ts, te] = tb._t; const cx = (tb.center - bc) / k; tb.center = vert ? cx : -cx;
    const cr = Math.round(tb._c); delete tb._c;
    const xa = vert ? Math.max(0, Math.round(cr - tb.width * k / 2)) : o0 + ts, xb = vert ? Math.min(w, Math.round(cr + tb.width * k / 2)) : o0 + te;
    const ya = vert ? o0 + ts : Math.max(0, Math.round(cr - tb.width * k / 2)), yb = vert ? o0 + te : Math.min(h, Math.round(cr + tb.width * k / 2));
    tb.color = (xb > xa && yb > ya) ? samp(xa, ya, xb, yb) : "#c8ccd2"; delete tb._t; });
  // thân: bỏ đoạn tab, đổi về pixel ảnh gốc
  const bodyLo = Math.min(...lo.slice(a0, a1).filter(v => v < 1e9)), bodyHi = Math.max(...hi.slice(a0, a1));
  const body = vert ? {x0: bodyLo / k, x1: (bodyHi + 1) / k, y0: (o0 + a0) / k, y1: (o0 + a1) / k}
                    : {x0: (o0 + a0) / k, x1: (o0 + a1) / k, y0: bodyLo / k, y1: (bodyHi + 1) / k};
  const pad = 1 / k;   // 1 px ở độ phân giải thu nhỏ
  body.x0 = Math.max(0, body.x0 - pad); body.y0 = Math.max(0, body.y0 - pad); body.x1 = Math.min(W, body.x1 + pad); body.y1 = Math.min(H, body.y1 + pad);
  if ((body.x1 - body.x0) < W * 0.05 || (body.y1 - body.y0) < H * 0.05) return null;
  return {body, tabs};
}

/**
 * mount(container, {imageUrl, detections, width, height, classNames}) → {dispose}
 * Trả Promise; nếu không có WebGL hiển thị thông báo thay thế.
 */
export async function mountCell3D(container, {imageUrl, detections = [], width, height, classNames = {}}) {
  container.classList.add("c3d");
  container.innerHTML = "";
  const note = '<div class="c3d-note">Mô hình 3D minh họa: ảnh thật dán lên cell dựng sẵn, không phải dựng lại 3D từ ảnh.</div>';
  if (!webglOK()) {
    container.innerHTML = `<div class="c3d-fallback">Máy này chưa bật WebGL nên không xem được 3D. Bạn vẫn xem được ảnh 2D ở tab bên cạnh.</div>${note}`;
    return {dispose() {}};
  }
  const T = await import("./vendor/three-0.187.0.min.js");
  const {OrbitControls} = await import("./vendor/OrbitControls.js");

  const stage = document.createElement("div"); stage.className = "c3d-stage";
  const canvas = document.createElement("canvas"); stage.append(canvas);
  const hud = document.createElement("div"); hud.className = "c3d-hud";
  hud.innerHTML = `<button type="button" class="btn sm" data-a="reset">Về góc nhìn đầu</button>
    <button type="button" class="btn sm" data-a="spin">Dừng tự xoay</button>
    <button type="button" class="btn sm" data-a="look">Nhìn quanh: Tắt</button>`;
  const legend = document.createElement("div"); legend.className = "legend c3d-legend";
  const used = [...new Set(detections.map(d => d.cls))];
  legend.innerHTML = (used.length ? used.map(k => `<span><i style="background:${COLORS[k] || "#facc15"}"></i>${classNames[k] || k}</span>`).join("") : "<span>Không có lỗi để đánh dấu</span>")
    + "<span>Kéo chuột: xoay · cuộn: phóng to · nhấp đúp: về lại</span>";
  container.append(stage, hud, legend);
  container.insertAdjacentHTML("beforeend", note);

  // ---- renderer / scene ----
  let renderer;
  try { renderer = new T.WebGLRenderer({canvas, antialias: true, alpha: true, powerPreference: "low-power"}); }
  catch (e) { container.innerHTML = `<div class="c3d-fallback">Không khởi tạo được WebGL (${e.message}).</div>${note}`; return {dispose() {}}; }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = T.SRGBColorSpace;
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(35, 1, 0.1, 100);
  scene.add(new T.AmbientLight(0xffffff, 1.6));
  const key = new T.DirectionalLight(0xffffff, 1.6); key.position.set(3, 4, 6); scene.add(key);
  const back = new T.DirectionalLight(0x88aaff, 0.7); back.position.set(-3, 2, -5); scene.add(back);

  // ---- tải ảnh, tự cắt cell khỏi nền, tìm tab hai đầu ngắn ----
  const tex0 = await new Promise((res, rej) => new T.TextureLoader().load(imageUrl, res, undefined, rej));
  const srcImg = tex0.image; tex0.dispose();
  const W0 = srcImg.naturalWidth || srcImg.width, H0 = srcImg.naturalHeight || srcImg.height;
  let info = null; try { info = analyzeCell(srcImg, W0, H0); } catch (e) { info = null; }
  const crop = info ? info.body : {x0: 0, y0: 0, x1: W0, y1: H0};
  const bw = crop.x1 - crop.x0, bh = crop.y1 - crop.y0;
  const BIG = 3.6, unit = BIG / Math.max(bw, bh);       // 1 px ảnh = unit đơn vị thế giới
  const CW = bw * unit, CH = bh * unit, aspect = CW / CH;
  const D = 0.1;                                         // tấm mỏng (cell thật ~7 mm, phóng đại nhẹ)
  const cell = new T.Group(); scene.add(cell);
  const bodyGeo = new T.ExtrudeGeometry(roundedRect(T, CW + 0.05, CH + 0.05, 0.05), {depth: D, bevelEnabled: true, bevelThickness: 0.012, bevelSize: 0.012, bevelSegments: 2, curveSegments: 4});
  bodyGeo.translate(0, 0, -D / 2);
  cell.add(new T.Mesh(bodyGeo, new T.MeshStandardMaterial({color: 0xaab2bd, metalness: 0.35, roughness: 0.45})));
  // tab: chỉ vẽ ở đầu ngắn nơi ảnh có tab thật
  const longV = CH >= CW;
  (info?.tabs || []).forEach(tb => {
    const tl = tb.len * unit, tw = tb.width * unit, off = tb.center * unit;
    const geo = longV ? new T.BoxGeometry(tw, tl, 0.035) : new T.BoxGeometry(tl, tw, 0.035);
    const m = new T.Mesh(geo, new T.MeshStandardMaterial({color: new T.Color(tb.color), metalness: 0.7, roughness: 0.4}));
    const sgn = longV ? (tb.side === "start" ? 1 : -1) : (tb.side === "end" ? 1 : -1);
    if (longV) m.position.set(off, sgn * (CH / 2 + tl / 2 - 0.02), 0); else m.position.set(sgn * (CW / 2 + tl / 2 - 0.02), off, 0);
    cell.add(m);
  });
  // ảnh đã cắt làm mặt trước
  const cc = document.createElement("canvas"), sc = Math.min(1, 1600 / Math.max(bw, bh));
  cc.width = Math.round(bw * sc); cc.height = Math.round(bh * sc);
  cc.getContext("2d").drawImage(srcImg, crop.x0, crop.y0, bw, bh, 0, 0, cc.width, cc.height);
  const tex = new T.CanvasTexture(cc); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 4;
  const face = new T.Mesh(new T.PlaneGeometry(CW, CH), new T.MeshStandardMaterial({map: tex, roughness: 0.55, metalness: 0.1}));
  face.position.z = D / 2 + 0.014; cell.add(face);
  const backFace = new T.Mesh(new T.PlaneGeometry(CW, CH), new T.MeshStandardMaterial({color: 0x8f99a8, metalness: 0.3, roughness: 0.5}));
  backFace.position.z = -D / 2 - 0.014; backFace.rotation.y = Math.PI; cell.add(backFace);

  // ---- lớp lỗi: viền phát sáng, tọa độ quy đổi sang vùng đã cắt ----
  const oc = overlayCanvas(detections, W0, H0, crop);
  const otex = new T.CanvasTexture(oc); otex.colorSpace = T.SRGBColorSpace;
  const over = new T.Mesh(new T.PlaneGeometry(CW, CH), new T.MeshBasicMaterial({map: otex, transparent: true, depthWrite: false}));
  over.position.z = D / 2 + 0.02; cell.add(over);
  const markers = detections.map(d => {
    const [x1, y1, x2, y2] = d.box || [0, 0, 0, 0];
    const cx = (((x1 + x2) / 2 - crop.x0) / bw - 0.5) * CW, cy = (0.5 - ((y1 + y2) / 2 - crop.y0) / bh) * CH;
    const col = new T.Color(COLORS[d.cls] || "#facc15");
    const ring = new T.Mesh(new T.RingGeometry(0.08, 0.1, 24), new T.MeshBasicMaterial({color: col, transparent: true, side: T.DoubleSide, depthWrite: false}));
    ring.position.set(Math.max(-CW / 2, Math.min(CW / 2, cx)), Math.max(-CH / 2, Math.min(CH / 2, cy)), D / 2 + 0.04); cell.add(ring);
    return {m: {scale: {setScalar() {}}}, ring};
  });

  // ---- điều khiển ----
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true; controls.dampingFactor = 0.08; controls.enablePan = false;
  controls.minDistance = 3.5; controls.maxDistance = 14; controls.autoRotate = true; controls.autoRotateSpeed = 1.2;
  const fit = () => Math.max(CH, CW * 0.75) * 1.55 + 0.9;
  const home = () => { camera.position.set(fit() * 0.22, fit() * 0.12, fit()); controls.target.set(0, 0, 0); controls.update(); };
  controls.addEventListener("start", () => { controls.autoRotate = false; hud.querySelector('[data-a="spin"]').textContent = "Tự xoay"; });

  // chế độ "nhìn quanh": cell lắc nhẹ theo vị trí chuột, không cần nhấn giữ
  let look = false, mx = 0, my = 0;
  const onMove = e => { const r = canvas.getBoundingClientRect(); mx = (e.clientX - r.left) / r.width - 0.5; my = (e.clientY - r.top) / r.height - 0.5; };
  canvas.addEventListener("pointermove", onMove);
  hud.addEventListener("click", e => {
    const a = e.target.closest("[data-a]")?.dataset.a; if (!a) return;
    if (a === "reset") { controls.autoRotate = false; look = false; home(); cell.rotation.set(0, 0, 0); }
    if (a === "spin") { controls.autoRotate = !controls.autoRotate; e.target.textContent = controls.autoRotate ? "Dừng tự xoay" : "Tự xoay"; }
    if (a === "look") { look = !look; e.target.textContent = "Nhìn quanh: " + (look ? "Bật" : "Tắt"); if (look) controls.autoRotate = false; else cell.rotation.set(0, 0, 0); }
  });
  canvas.addEventListener("dblclick", () => { controls.autoRotate = false; look = false; home(); cell.rotation.set(0, 0, 0); });

  function resize() {
    const w = stage.clientWidth || 600, h = Math.max(300, Math.round(w * (aspect < 0.7 ? 0.95 : 0.72)));
    stage.style.height = h + "px"; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(resize); ro.observe(stage); resize(); home();

  // ---- vòng lặp: chỉ chạy khi hiển thị ----
  let raf = 0, visible = true, alive = true; const t0 = performance.now();
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const t = (now - t0) / 1000;
    if (look) { cell.rotation.y += ((mx * 1.2) - cell.rotation.y) * 0.1; cell.rotation.x += ((my * 0.8) - cell.rotation.x) * 0.1; }
    markers.forEach((o, i) => {
      const p = (t * 0.9 + i * 0.3) % 1;
      o.ring.scale.setScalar(1 + p * 1.8); o.ring.material.opacity = 1 - p; o.m.scale.setScalar(1 + Math.sin(t * 6 + i) * 0.2);
    });
    controls.update(); renderer.render(scene, camera);
  }
  const run = on => { if (!alive) return; cancelAnimationFrame(raf); if (on) raf = requestAnimationFrame(frame); };
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; run(visible && !document.hidden); });
  io.observe(stage);
  const onVis = () => run(visible && !document.hidden);
  document.addEventListener("visibilitychange", onVis);
  canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); run(false); stage.innerHTML = '<div class="c3d-fallback">Mất ngữ cảnh WebGL. Đóng và mở lại cửa sổ để xem 3D.</div>'; });
  run(true);

  return {dispose() {
    alive = false; cancelAnimationFrame(raf); ro.disconnect(); io.disconnect();
    document.removeEventListener("visibilitychange", onVis); controls.dispose();
    scene.traverse(o => { o.geometry?.dispose(); const m = o.material; if (m) { (Array.isArray(m) ? m : [m]).forEach(x => { x.map?.dispose(); x.dispose(); }); } });
    renderer.dispose(); container.innerHTML = "";
  }};
}
window.Cell3D = {mount: mountCell3D};
window.Cell3D.analyze = analyzeCell;
