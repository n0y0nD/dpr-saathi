// The "What it checks" section: press a button and that part of the road opens. Left alone it goes through them once
// in a while; any press or drag hands control to the visitor.
import * as THREE from 'three';
import {createRoad} from './model.js';
import {EX} from './example.js';

const VIEWS = {
  whole: {az: 30, el: 25, d: 92, at: [2.5, -1, 0]},
  layers: {az: -22, el: 14, d: 39, at: [-17, 4, 0]},
  bridge: {az: 22, el: 17, d: 49, at: [15.5, 1.6, 0]},
  rail: {az: 12, el: 15, d: 40, at: [-12.5, 1.4, 3]},
};
const LABELS = {
  layers: {schedule: `${EX.layer.name} ${EX.layer.schedule} mm`, estimate: `${EX.layer.name} ${EX.layer.estimate} mm`},
  bridge: {schedule: EX.span.schedule.join(' x ') + ' m', estimate: EX.span.estimate.join(' x ') + ' m'},
  rail: {estimate: `${EX.rail.estimate} of ${EX.rail.schedule} m`, missing: `${EX.rail.schedule - EX.rail.estimate} m of rail`},
};
const DOC = {schedule: 'Schedule B', estimate: 'Cost Estimate', missing: 'Left out'};
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

export function start(stage, buttons) {
  const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true, powerPreference: 'high-performance'});
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.25;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  const canvas = renderer.domElement; stage.prepend(canvas);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 1, 300);
  const road = createRoad(); scene.add(road.root);
  scene.add(new THREE.HemisphereLight(0x8fb6ea, 0x1a2436, 1.5));
  const moon = new THREE.DirectionalLight(0xcfe0ff, 2.5); moon.position.set(-24, 34, 30); moon.castShadow = true;
  moon.shadow.mapSize.set(2048, 2048); moon.shadow.bias = -.0006; moon.shadow.normalBias = .05;
  Object.assign(moon.shadow.camera, {left: -40, right: 40, top: 28, bottom: -28, near: 5, far: 100}); scene.add(moon);

  const tags = Object.fromEntries(Object.keys(DOC).map((k) => {
    const t = document.createElement('div'), b = document.createElement('b'); t.className = `pin ${k}`; t.append(DOC[k], b); stage.append(t);
    return [k, {t, b}];
  }));
  const names = EX.layers.map(([name]) => { const t = document.createElement('div'); t.className = 'name'; t.textContent = name; stage.append(t); return t; });
  const pose = {layers: 0, bridge: 0, rail: 0}, cam = {...VIEWS.whole, at: [...VIEWS.whole.at]};
  let view = 'whole', turn = 0, turnTo = 0, time = 0, last = 0, seen = false, touched = still, hold = 0, ratio = Math.min(devicePixelRatio, 1.75), slow = 0, frames = 0;

  function show(name) {
    view = name; turnTo = 0; hold = 0;
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === name)));
    for (const k in tags) tags[k].b.textContent = (LABELS[name] || {})[k] || '';
    wake();
  }
  buttons.forEach((b) => b.addEventListener('click', () => { touched = true; show(view === b.dataset.view ? 'whole' : b.dataset.view); }));
  let drag = null;
  canvas.addEventListener('pointerdown', (e) => { drag = e.clientX; touched = true; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', (e) => { if (drag === null) return; turnTo = THREE.MathUtils.clamp(turnTo - (e.clientX - drag) * .25, -50, 50); drag = e.clientX; wake(); });
  for (const n of ['pointerup', 'pointercancel']) canvas.addEventListener(n, () => { drag = null; });

  function size() {
    const w = stage.clientWidth, h = stage.clientHeight;
    renderer.setPixelRatio(ratio); renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); wake();
  }
  new ResizeObserver(size).observe(stage);
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; last = 0; wake(); }, {threshold: .15}).observe(stage);

  const v = new THREE.Vector3();
  let queued = false;
  function wake() { if (!queued && seen) { queued = true; requestAnimationFrame(tick); } }
  function tick(now) {
    queued = false;
    const raw = last ? (now - last) / 1000 : .016, dt = Math.min(.05, raw); last = now;
    if (!still) time += dt;
    if (!touched && (hold += dt) > (view === 'whole' ? 3 : 5.5)) { const order = ['whole', 'layers', 'bridge', 'rail']; show(order[(order.indexOf(view) + 1) % 4]); }
    const k = still ? 1 : 1 - Math.exp(-dt * 3.6);
    let moving = 0;
    const to = (a, b) => { const n = a + (b - a) * k; moving += Math.abs(b - n); return n; };
    for (const p in pose) pose[p] = to(pose[p], view === p ? 1 : 0);
    const goal = VIEWS[view]; for (const p of ['az', 'el', 'd']) cam[p] = to(cam[p], goal[p]);
    cam.at = cam.at.map((a, i) => to(a, goal.at[i])); turn = to(turn, turnTo);
    road.update({...Object.fromEntries(Object.entries(pose).map(([p, x]) => [p, x < .002 ? 0 : x])), time});
    const az = (cam.az + turn + (still ? 0 : Math.sin(time * .25) * 2)) * Math.PI / 180, el = cam.el * Math.PI / 180;
    const d = cam.d * Math.max(1, 1.45 / camera.aspect);      // narrow screens step back so nothing is cut off
    camera.position.set(cam.at[0] + d * Math.sin(az) * Math.cos(el), cam.at[1] + d * Math.sin(el), cam.at[2] + d * Math.cos(az) * Math.cos(el));
    camera.lookAt(...cam.at);
    renderer.render(scene, camera);
    const w = stage.clientWidth, h = stage.clientHeight, on = view !== 'whole' && pose[view] > .75;
    for (const name in tags) {
      const {t} = tags[name], use = on && !!(LABELS[view] || {})[name];
      t.classList.toggle('on', use);
      if (!use) continue;
      v.copy(road.anchors[name]).project(camera);
      const half = t.offsetWidth / 2 + 8;
      t.style.transform = `translate(${Math.min(w - half, Math.max(half, (v.x + 1) / 2 * w))}px, ${(1 - v.y) / 2 * h}px) translate(-50%, -100%)`;
    }
    names.forEach((t, i) => {
      t.classList.toggle('on', on && view === 'layers');
      v.copy(road.corners[i]).project(camera);
      t.style.transform = `translate(${(v.x + 1) / 2 * w + 14}px, ${(1 - v.y) / 2 * h}px) translate(0, -50%)`;
    });
    // step down on slow graphics chips
    if (++frames > 20 && raw < .5) { slow = slow * .95 + raw * .05; if (slow > .034 && ratio > .8) { if (ratio > 1) ratio = 1; else { ratio = .75; renderer.shadowMap.enabled = false; scene.traverse((o) => { if (o.material) [].concat(o.material).forEach((m) => { m.needsUpdate = true; }); }); } frames = 0; slow = 0; size(); } }
    if (!still || moving > .01) wake();
  }
  size(); show('whole');
  return {show};
}
