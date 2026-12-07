/* landing.js – hero 3D: module pin pouch tự dựng bằng three.js (offline, vendor),
   ưu tiên video media/hero.mp4 nếu có, fallback CSS 3D khi không có WebGL. */
const canvas = document.getElementById("hero3d");
const css = document.getElementById("cssBattery");
const video = document.getElementById("heroVideo");
let mode = "landing";            // landing | login | app
let api = {setMode() {}};
window.Hero = {setMode: m => { mode = m; api.setMode(m); }};
document.addEventListener("viewchange", e => window.Hero.setMode(e.detail));

function useCss(reason) {
  console.info("[hero] dùng fallback CSS 3D:", reason);
  canvas.classList.add("hidden"); css.classList.remove("hidden");
  window.Hero.kind = "css";
}

function webglOK() {
  try { const c = document.createElement("canvas");
        return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl"))); }
  catch { return false; }
}

async function tryVideo() {
  // Bật video: đặt file vào static/media/hero.mp4 và thêm data-hero-video="media/hero.mp4" vào thẻ <html>
  const src = document.documentElement.dataset.heroVideo; if (!src) return false;
  try {
    video.src = src; video.autoplay = true; video.classList.remove("hidden"); canvas.classList.add("hidden");
    await video.play().catch(() => {});
    window.Hero.kind = "video"; return true;
  } catch { return false; }
}

async function boot() {
  if (await tryVideo()) return;
  if (!webglOK()) return useCss("không có WebGL");
  let T;
  let OC;
  try { T = await import("./vendor/three-0.187.0.min.js"); OC = (await import("./vendor/OrbitControls.js")).OrbitControls; window.__OC = OC; }
  catch (e) { return useCss("không tải được three.js: " + e.message); }
  try { api = buildScene(T, OC); window.Hero.kind = "webgl"; api.setMode(mode); }
  catch (e) { console.warn(e); useCss("lỗi khởi tạo WebGL"); }
}

function roundedRect(T, w, h, r) {
  const s = new T.Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y); return s;
}

function buildScene(T, OrbitControls) {
  const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new T.WebGLRenderer({canvas, antialias: true, alpha: false, powerPreference: "low-power"});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = T.SRGBColorSpace;
  renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  const scene = new T.Scene();
  const bgc = () => parseInt((CV("stage") || "#070b14").replace("#", ""), 16);
  scene.background = new T.Color(bgc());
  scene.fog = new T.Fog(bgc(), 9, 22);
  window.addEventListener("themechange", () => { scene.background.setHex(bgc()); scene.fog.color.setHex(bgc()); });
  const camera = new T.PerspectiveCamera(36, 1, 0.1, 60);

  // --- môi trường phản chiếu đơn giản (studio) cho kim loại ---
  const env = new T.Scene();
  const em = c => new T.MeshBasicMaterial({color: c, side: T.BackSide});
  env.add(new T.Mesh(new T.BoxGeometry(20, 20, 20), em(0x1a2438)));
  const panel = (c, x, y, z, w, h, ry = 0, rx = 0) => {
    const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({color: c, side: T.DoubleSide}));
    m.position.set(x, y, z); m.rotation.set(rx, ry, 0); env.add(m);
  };
  panel(0xffffff, 0, 8, 0, 10, 4, 0, Math.PI / 2);
  panel(0x7dd3fc, -9, 2, 0, 6, 8, Math.PI / 2);
  panel(0xa78bfa, 9, 1, -2, 5, 6, -Math.PI / 2);
  panel(0xffffff, 0, 2, 9, 8, 3, Math.PI);
  const pmrem = new T.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(env, 0.03).texture; pmrem.dispose();

  // --- đèn ---
  scene.add(new T.HemisphereLight(0x9ec9ff, 0x0a0f1a, 0.55));
  const key = new T.DirectionalLight(0xffffff, 1.6); key.position.set(4, 6, 5); scene.add(key);
  const rim = new T.PointLight(0x22d3ee, 18, 14); rim.position.set(-3.5, 1.5, -3); scene.add(rim);
  const fill = new T.PointLight(0x8b5cf6, 10, 12); fill.position.set(3.5, -1, 3); scene.add(fill);

  // --- module pin: các cell pouch ---
  const module = new T.Group(); scene.add(module);
  const W = 1.7, H = 2.3, D = 0.11, N = 7, GAP = 0.2;
  const bodyGeo = new T.ExtrudeGeometry(roundedRect(T, W, H, 0.12), {depth: D, bevelEnabled: true, bevelThickness: 0.03, bevelSize: 0.04, bevelSegments: 3, curveSegments: 6});
  bodyGeo.translate(0, 0, -D / 2);
  const sealGeo = new T.ExtrudeGeometry(roundedRect(T, W + 0.16, H + 0.16, 0.14), {depth: 0.012, bevelEnabled: false, curveSegments: 6});
  sealGeo.translate(0, 0, -0.006);
  const pouchMat = new T.MeshStandardMaterial({color: 0xd4dbe4, metalness: 0.55, roughness: 0.3});
  const sealMat = new T.MeshStandardMaterial({color: 0xaab3bf, metalness: 0.5, roughness: 0.4});
  const cuMat = new T.MeshStandardMaterial({color: 0xd9894a, metalness: 1, roughness: 0.28});
  const alMat = new T.MeshStandardMaterial({color: 0xe6eaf0, metalness: 1, roughness: 0.22});
  const tabGeo = new T.BoxGeometry(0.34, 0.42, 0.014);
  const cells = [];
  for (let i = 0; i < N; i++) {
    const g = new T.Group();
    g.add(new T.Mesh(bodyGeo, pouchMat));
    g.add(new T.Mesh(sealGeo, sealMat));
    const t1 = new T.Mesh(tabGeo, cuMat); t1.position.set(-0.42, H / 2 + 0.28, 0);
    const t2 = new T.Mesh(tabGeo, alMat); t2.position.set(0.42, H / 2 + 0.28, 0);
    g.add(t1, t2);
    g.position.z = (i - (N - 1) / 2) * GAP;
    module.add(g); cells.push(g);
  }
  // khung + busbar
  const frameMat = new T.MeshStandardMaterial({color: 0x1e293b, metalness: 0.6, roughness: 0.5});
    // dây đai thép mỏng (không che mặt cell)
  const strapGeo = new T.BoxGeometry(0.05, 0.12, (N - 1) * GAP + 0.32);
  [[-W / 2 - 0.1, 0.6], [W / 2 + 0.1, 0.6], [-W / 2 - 0.1, -0.6], [W / 2 + 0.1, -0.6]].forEach(([x, y]) => { const m = new T.Mesh(strapGeo, frameMat); m.position.set(x, y, 0); module.add(m); });
  const tray = new T.Mesh(new T.BoxGeometry(W + 0.35, 0.1, (N - 1) * GAP + 0.48), frameMat); tray.position.y = -H / 2 - 0.16; module.add(tray);
  const busMat = new T.MeshStandardMaterial({color: 0xb87333, metalness: 1, roughness: 0.3});
  [-0.42, 0.42].forEach(x => { const b = new T.Mesh(new T.BoxGeometry(0.4, 0.06, (N - 1) * GAP + 0.1), busMat); b.position.set(x, H / 2 + 0.5, 0); module.add(b); });
  module.rotation.set(0.12, -0.75, 0); module.scale.setScalar(0.85);

  // --- tia quét camera kiểm tra ---
  const beamMat = new T.MeshBasicMaterial({color: 0x22d3ee, transparent: true, opacity: 0.18, blending: T.AdditiveBlending, side: T.DoubleSide, depthWrite: false});
  const beam = new T.Mesh(new T.PlaneGeometry(W + 0.8, (N - 1) * GAP + 1.0), beamMat); beam.rotation.x = -Math.PI / 2; module.add(beam);
  const lineMat = new T.MeshBasicMaterial({color: 0x67e8f9, transparent: true, opacity: 0.95, blending: T.AdditiveBlending, depthWrite: false});
  const laser = new T.Mesh(new T.BoxGeometry(W + 0.5, 0.012, 0.012), lineMat); module.add(laser);
  const laserGlow = new T.Mesh(new T.PlaneGeometry(W + 0.6, 0.16), new T.MeshBasicMaterial({color: 0x22d3ee, transparent: true, opacity: 0.35, blending: T.AdditiveBlending, depthWrite: false}));
  module.add(laserGlow);

  // --- điểm lỗi (đỏ nhấp nháy) trên mặt cell ngoài cùng ---
  const front = cells[N - 1], frontZ = front.position.z + D / 2 + 0.035;
  const dotGeo = new T.SphereGeometry(0.035, 12, 12), ringGeo = new T.RingGeometry(0.07, 0.095, 32);
  const defects = [[-0.45, 0.6], [0.5, -0.35], [0.15, 0.95], [-0.3, -0.8]].map(([x, y]) => {
    const dot = new T.Mesh(dotGeo, new T.MeshBasicMaterial({color: 0xff3b3b, transparent: true}));
    const ring = new T.Mesh(ringGeo, new T.MeshBasicMaterial({color: 0xff4d4d, transparent: true, side: T.DoubleSide, depthWrite: false}));
    dot.position.set(x, y, frontZ); ring.position.set(x, y, frontZ + 0.002);
    module.add(dot, ring); dot.scale.setScalar(0.001); ring.scale.setScalar(0.001);
    return {dot, ring, y, hitAt: -99};
  });

  // --- hạt bụi sáng ---
  const P = 260, pos = new Float32Array(P * 3);
  for (let i = 0; i < P; i++) { pos[i * 3] = (Math.random() - .5) * 16; pos[i * 3 + 1] = (Math.random() - .5) * 9; pos[i * 3 + 2] = (Math.random() - .5) * 12 - 2; }
  const pg = new T.BufferGeometry(); pg.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
  const points = new T.Points(pg, new T.PointsMaterial({color: 0x67e8f9, size: 0.025, transparent: true, opacity: 0.55, depthWrite: false}));
  scene.add(points);
  const grid = new T.GridHelper(30, 40, 0x1d4ed8, 0x1e293b); grid.position.y = -H / 2 - 0.25;
  grid.material.transparent = true; grid.material.opacity = 0.35; scene.add(grid);

  // --- camera, layout ---
  const camTarget = {x: 0, y: 0.2, z: 7.4}, camLook = new T.Vector3(0, 0.25, 0);
  let offsetX = 0;
  function resize() {
    const w = innerWidth, h = innerHeight;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    offsetX = w > 900 ? -2.6 : 0;  // đẩy module sang phải khi có chữ bên trái
    camera.fov = w < 600 ? 48 : 36;
  }
  addEventListener("resize", resize); resize();
  camera.position.set(0, 2.5, 16);

  const mouse = {x: 0, y: 0, sx: 0, sy: 0};
  addEventListener("pointermove", e => { mouse.x = e.clientX / innerWidth - .5; mouse.y = e.clientY / innerHeight - .5; }, {passive: true});

  // --- kéo chuột để xoay / cuộn để phóng to (chỉ vùng bên phải trên màn hình rộng) ---
  const dragEl = document.getElementById("heroDrag");
  const controls = new OrbitControls(camera, dragEl);
  controls.enableDamping = true; controls.dampingFactor = 0.08; controls.enablePan = false;
  controls.minDistance = 4; controls.maxDistance = 13; controls.rotateSpeed = 0.7;
  let userMoved = false;
  controls.addEventListener("start", () => { userMoved = true; dragEl.classList.add("grabbing"); });
  controls.addEventListener("end", () => dragEl.classList.remove("grabbing"));
  dragEl.addEventListener("dblclick", () => { userMoved = false; });   // nhấp đúp: về lại góc nhìn ban đầu
  const setControls = () => { controls.enabled = mode === "landing" && innerWidth > 900; dragEl.style.display = controls.enabled ? "" : "none"; };
  addEventListener("resize", setControls);

  let running = true, raf = 0, t0 = performance.now(), last = t0, spin = 0, speed = 1;
  const ease = (a, b, k) => a + (b - a) * k;
  const k0 = dt => 1 - Math.pow(0.001, dt);
  function frame(now) {
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const t = (now - t0) / 1000;
    if (mode === "landing") { camTarget.x = 0; camTarget.y = 0.35; camTarget.z = innerWidth < 600 ? 9.5 : 7.4; speed = 1; }
    else { camTarget.x = 0; camTarget.y = 0.8; camTarget.z = 6.2; speed = 0.45; }
    // intro ease-in + parallax (dừng khi người xem tự xoay)
    module.position.x = ease(module.position.x, mode === "landing" ? -offsetX : 0, k0(dt));
    if (!userMoved) {
      mouse.sx = ease(mouse.sx, mouse.x, 0.05); mouse.sy = ease(mouse.sy, mouse.y, 0.05);
      const k = k0(dt);
      camera.position.x = ease(camera.position.x, camTarget.x + mouse.sx * 1.2, k * 1.2);
      camera.position.y = ease(camera.position.y, camTarget.y - mouse.sy * 0.8, k * 1.2);
      camera.position.z = ease(camera.position.z, camTarget.z, k * 0.9);
      camLook.x = module.position.x * 0.55; camLook.y = 0.25;
      controls.target.copy(camLook); camera.lookAt(camLook);
      if (!RM) spin += dt * 0.22 * speed;
      module.rotation.y = -0.8 + Math.sin(spin) * 0.5 + mouse.sx * 0.25;
      module.rotation.x = 0.1 + mouse.sy * 0.08;
    }
    setControls(); controls.update();
    module.position.y = Math.sin(t * 0.8) * 0.05;
    // tia quét đi từ dưới lên
    const period = 3.2, ph = (t % period) / period, sy = -H / 2 + ph * (H + 0.3);
    beam.position.y = sy; laser.position.set(0, sy, frontZ + 0.02); laserGlow.position.set(0, sy, frontZ + 0.03);
    beamMat.opacity = 0.12 + Math.sin(ph * Math.PI) * 0.1;
    defects.forEach(d => {
      if (Math.abs(sy - d.y) < 0.04 && t - d.hitAt > 1) d.hitAt = t;
      const a = t - d.hitAt, on = a < 2.6;
      const s = on ? Math.min(1, a * 6) * (1 + Math.sin(t * 9) * 0.15) : Math.max(0.001, d.dot.scale.x * 0.9);
      d.dot.scale.setScalar(s);
      d.ring.scale.setScalar(on ? 1 + (a * 1.6 % 1) * 1.4 : 0.001);
      d.ring.material.opacity = on ? 1 - (a * 1.6 % 1) : 0;
    });
    points.rotation.y = t * 0.01;
    renderer.render(scene, camera);
  }
  raf = requestAnimationFrame(frame);
  function setRun(on) { if (on === running) return; running = on; if (on) { last = performance.now(); raf = requestAnimationFrame(frame); } else cancelAnimationFrame(raf); }
  document.addEventListener("visibilitychange", () => setRun(!document.hidden && mode !== "app"));
  canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); setRun(false); useCss("mất WebGL context"); });
  return {setMode(m) { setRun(m !== "app" && !document.hidden); }};
}

boot();
