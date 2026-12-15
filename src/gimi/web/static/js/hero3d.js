// The hero scene: pages flow toward a model, through a silver ring.
// Clean slips pass. A poisoned slip tarnishes the ring and drops out.
//
// Everything is drawn with one instanced mesh (all slips in a single draw
// call) and one torus, so the scene stays light on a laptop GPU.

import * as THREE from "../vendor/three.min.js";

const SLIPS = 54;
const TRACK = 20; // length of the path along x; the ring sits at x = 0
const HOLE = 1.25; // slips stay inside this radius so they fit through the ring

const CELADON = new THREE.Color("#c4d8cc");
const PASSED = new THREE.Color("#f2f7f4");
const TARNISH = new THREE.Color("#2e2239");
const RING_CLEAN = new THREE.Color("#ffffff");
const RING_TARNISHED = new THREE.Color("#6f5488");

/** A small repeatable random generator, so the scene looks the same on every load. */
function seeded(seed) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** A "matcap": a picture of a lit ball. The material copies its shading,
 *  which gives polished metal without any lights or reflections to compute. */
function matcap(stops) {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = stops[stops.length - 1];
  ctx.fillRect(0, 0, size, size);
  const main = ctx.createRadialGradient(size * 0.36, size * 0.3, 4, size * 0.5, size * 0.5, size * 0.56);
  stops.forEach((colour, index) => main.addColorStop(index / (stops.length - 1), colour));
  ctx.fillStyle = main;
  ctx.beginPath();
  ctx.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
  ctx.fill();
  // A second, cooler light from below right, as polished metal has.
  const rim = ctx.createRadialGradient(size * 0.74, size * 0.8, 2, size * 0.74, size * 0.8, size * 0.3);
  rim.addColorStop(0, "rgba(235,242,246,0.75)");
  rim.addColorStop(1, "rgba(235,242,246,0)");
  ctx.fillStyle = rim;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

/** A slip of paper with a few lines of "text" on it. */
function slipTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 72;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, 256, 72);
  ctx.fillStyle = "rgba(16,37,31,0.55)";
  ctx.fillRect(18, 14, 150, 9);
  ctx.fillStyle = "rgba(16,37,31,0.28)";
  ctx.fillRect(18, 33, 214, 6);
  ctx.fillRect(18, 48, 176, 6);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

const smooth = (edge0, edge1, x) => {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
};

export function startHero(canvas, { animate }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 80);
  const stage = new THREE.Group();
  scene.add(stage);

  // The ring. Turned so its hole faces along the path of the slips.
  const ringMaterial = new THREE.MeshMatcapMaterial({
    matcap: matcap(["#ffffff", "#e9eef1", "#b3bdc4", "#66727b", "#222a2f"]),
  });
  const ring = new THREE.Mesh(new THREE.TorusGeometry(2.0, 0.13, 40, 200), ringMaterial);
  ring.rotation.y = Math.PI / 2;
  stage.add(ring);
  const halo = new THREE.Mesh(
    new THREE.TorusGeometry(2.42, 0.012, 12, 200),
    new THREE.MeshBasicMaterial({ color: "#9aa7ae" }),
  );
  halo.rotation.y = Math.PI / 2;
  stage.add(halo);

  // The slips: one mesh, drawn SLIPS times with different positions and colours.
  const slips = new THREE.InstancedMesh(
    new THREE.BoxGeometry(1.3, 0.37, 0.014),
    new THREE.MeshMatcapMaterial({
      matcap: matcap(["#ffffff", "#f3f6f4", "#d9e2dc", "#b4c2b9", "#8d9c93"]),
      map: slipTexture(),
    }),
    SLIPS,
  );
  slips.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  stage.add(slips);

  const random = seeded(20261215);
  const lanes = Array.from({ length: SLIPS }, (_, index) => {
    const radius = HOLE * Math.sqrt(random());
    const angle = random() * Math.PI * 2;
    return {
      y: Math.sin(angle) * radius,
      z: Math.cos(angle) * radius,
      speed: 0.85 + random() * 0.5,
      phase: random() * TRACK,
      wobble: random() * Math.PI * 2,
      poisoned: index % 5 === 2,
      lastX: -TRACK,
    };
  });

  const dummy = new THREE.Object3D();
  const colour = new THREE.Color();
  let pulse = 0;

  function place(time, dt) {
    lanes.forEach((lane, index) => {
      const x = ((lane.phase + time * lane.speed) % TRACK) - TRACK / 2;
      const past = Math.max(0, x); // distance beyond the ring
      const drift = Math.sin(x * 0.55 + lane.wobble) * 0.06;
      let scale = smooth(-TRACK / 2, -TRACK / 2 + 1.6, x) * (1 - smooth(TRACK / 2 - 1.6, TRACK / 2, x));

      if (lane.poisoned && past > 0) {
        // Tasted and rejected: darken, tumble, fall away.
        if (lane.lastX < 0) pulse = 1;
        dummy.position.set(x * 0.72, lane.y + drift - 0.34 * past * past, lane.z + past * 0.3);
        dummy.rotation.set(past * 1.5, 0.15, -past * 0.85);
        colour.copy(CELADON).lerp(TARNISH, smooth(0, 0.35, past));
        scale *= 1 - smooth(2.6, 4.2, past);
      } else {
        dummy.position.set(x, lane.y + drift, lane.z);
        dummy.rotation.set(Math.sin(x * 0.4 + lane.wobble) * 0.16, 0, drift * 0.8);
        colour.copy(CELADON).lerp(PASSED, lane.poisoned ? 0 : smooth(0, 1.2, past));
      }
      lane.lastX = x;
      dummy.scale.setScalar(Math.max(scale, 0.0001));
      dummy.updateMatrix();
      slips.setMatrixAt(index, dummy.matrix);
      slips.setColorAt(index, colour);
    });
    slips.instanceMatrix.needsUpdate = true;
    slips.instanceColor.needsUpdate = true;

    pulse *= Math.exp(-dt * 1.5);
    ringMaterial.color.copy(RING_CLEAN).lerp(RING_TARNISHED, pulse * 0.9);
    ring.rotation.x = Math.sin(time * 0.3) * 0.05;
  }

  // The view: the path runs from back left to front right.
  const base = { x: 0.14, y: -0.6 };
  const pointer = { x: 0, y: 0 };
  function resize() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    // A narrow canvas (a phone) needs the camera further back to fit the ring.
    camera.position.set(0, 0.5, camera.aspect < 1.25 ? 16 : 13.5);
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    stage.position.x = camera.aspect < 1.25 ? 0 : 0.9;
  }

  function draw(time, dt) {
    place(time, dt);
    stage.rotation.x += (base.x + pointer.y * 0.07 - stage.rotation.x) * 0.06;
    stage.rotation.y += (base.y + pointer.x * 0.1 - stage.rotation.y) * 0.06;
    renderer.render(scene, camera);
  }

  stage.rotation.set(base.x, base.y, 0);
  resize();

  if (!animate) {
    // Reduced motion: one still frame, chosen so a poisoned slip is mid-fall.
    const still = () => {
      resize();
      pulse = 0.45;
      draw(7.1, 0);
    };
    new ResizeObserver(still).observe(canvas);
    still();
    return;
  }

  new ResizeObserver(resize).observe(canvas);
  window.addEventListener("pointermove", (event) => {
    pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
  });

  let visible = true;
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
  }).observe(canvas);

  let time = 0;
  let last = performance.now();
  renderer.setAnimationLoop((now) => {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    // Nothing is drawn while the scene is scrolled away or the tab is hidden.
    if (!visible || document.hidden) return;
    time += dt;
    draw(time, dt);
  });
}
