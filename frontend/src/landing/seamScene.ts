import * as THREE from "three";

export type Progress = { v: number };
const TEAL = 0x3fd0c9, RED = 0xff6b5e, AMBER = 0xe3a21a;
const clamp = (v: number) => Math.min(1, Math.max(0, v));
const ease = (t: number) => 1 - Math.pow(1 - t, 3);

/** Two contract slabs joined by a seam. Scroll progress (0..1) tears, stitches and verifies it. */
export function mountSeam(canvas: HTMLCanvasElement, prog: Progress, reduced: boolean, opts: { z?: number; x?: number } = {}) {
  const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  r.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x0a1618, 0.05);
  const cam = new THREE.PerspectiveCamera(40, 1, 0.1, 60);
  scene.add(new THREE.AmbientLight(0x9fd8d4, 0.8));
  const key = new THREE.PointLight(TEAL, 45, 22);
  key.position.set(0, 0, 4);
  scene.add(key);

  const g = new THREE.Group();
  scene.add(g);

  const slab = (x: number, ry: number) => {
    const s = new THREE.Group();
    const geo = new THREE.BoxGeometry(2.4, 3.6, 0.12);
    s.add(new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0x10262a, metalness: 0.45, roughness: 0.35, transparent: true, opacity: 0.92 })));
    s.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: TEAL, transparent: true, opacity: 0.75 })));
    for (let i = 0; i < 7; i++) {
      const w = 1.7 - (i % 3) * 0.35;
      const bar = new THREE.Mesh(new THREE.BoxGeometry(w, 0.1, 0.02), new THREE.MeshBasicMaterial({ color: 0x2d5258 }));
      bar.position.set(-0.3 + (1.7 - w) / 2 - 0.2, 1.4 - i * 0.43, 0.07);
      s.add(bar);
    }
    s.position.x = x;
    s.rotation.y = ry;
    g.add(s);
  };
  slab(-2.6, 0.35);
  slab(2.6, -0.35);

  // Three fixable mismatches and one that has no safe fix (stays amber).
  const tears = [0, 1, 2, 3].map((i) => {
    const y = 1.2 - i * 0.8, fix = i < 3;
    const m = new THREE.Mesh(new THREE.OctahedronGeometry(0.17), new THREE.MeshBasicMaterial({ color: fix ? RED : AMBER }));
    m.position.set(0, y, 0);
    const th = new THREE.Mesh(new THREE.CylinderGeometry(0.024, 0.024, 2.6, 8), new THREE.MeshBasicMaterial({ color: TEAL }));
    th.rotation.z = Math.PI / 2;
    th.position.set(0, y, 0);
    th.scale.y = 0.0001;
    g.add(m, th);
    return { m, th, fix, i };
  });

  const N = 700, pos = new Float32Array(N * 3);
  for (let i = 0; i < N * 3; i += 3) {
    pos[i] = (Math.random() - 0.5) * 22;
    pos[i + 1] = (Math.random() - 0.5) * 14;
    pos[i + 2] = (Math.random() - 0.5) * 14 - 2;
  }
  const pg = new THREE.BufferGeometry();
  pg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  const pts = new THREE.Points(pg, new THREE.PointsMaterial({ color: TEAL, size: 0.035, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false }));
  scene.add(pts);

  g.position.x = opts.x ?? 0;
  let px = 0, py = 0, raf = 0, shown = prog.v;
  const clock = new THREE.Clock();
  const tealC = new THREE.Color(TEAL);

  const frame = () => {
    const t = clock.getElapsedTime();
    shown = reduced ? prog.v : shown + (prog.v - shown) * 0.07;
    const p = shown;
    g.rotation.y = reduced ? 0 : Math.sin(t * 0.25) * 0.12 + (p - 0.5) * 0.5;
    tears.forEach(({ m, th, fix, i }) => {
      const appear = ease(clamp((p - 0.04 - i * 0.04) / 0.2));
      const heal = fix ? ease(clamp((p - 0.4 - i * 0.12) / 0.18)) : 0;
      let s = appear * (1 - heal * 0.7) + 0.001;
      if (!fix && !reduced) s *= 1 + Math.sin(t * 3) * 0.08;
      m.scale.setScalar(s);
      m.rotation.y = reduced ? i : t * 1.2 + i;
      (m.material as THREE.MeshBasicMaterial).color.set(fix ? RED : AMBER).lerp(tealC, heal);
      th.scale.y = heal + 0.0001;
    });
    cam.position.x += (px * 0.5 - cam.position.x) * 0.05;
    cam.position.y += (py * 0.3 - cam.position.y) * 0.05;
    cam.lookAt(0, 0, 0);
    pts.rotation.y = reduced ? 0 : t * 0.02;
    r.render(scene, cam);
  };

  const resize = () => {
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    r.setSize(w, h, false);
    cam.aspect = w / h;
    const portrait = w / h < 0.9;
    g.rotation.z = portrait ? Math.PI / 2 : 0;
    cam.position.z = portrait ? 14 : opts.z ?? 8.4;
    cam.updateProjectionMatrix();
    if (reduced) frame();
  };
  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  const move = (e: PointerEvent) => {
    px = (e.clientX / window.innerWidth) * 2 - 1;
    py = -((e.clientY / window.innerHeight) * 2 - 1);
  };
  resize();
  if (reduced) frame();
  else {
    window.addEventListener("pointermove", move);
    const loop = () => {
      if (!document.hidden) frame();
      raf = requestAnimationFrame(loop);
    };
    loop();
  }

  return () => {
    cancelAnimationFrame(raf);
    ro.disconnect();
    window.removeEventListener("pointermove", move);
    scene.traverse((o) => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      (Array.isArray(mat) ? mat : mat ? [mat] : []).forEach((x) => x.dispose());
    });
    r.dispose();
  };
}
