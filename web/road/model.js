// A 64 m piece of highway with a small bridge, in metres. x runs along the road, y up, z across.
// update({layers, bridge, rail, time}) poses everything; each of the first three runs 0..1.
import * as THREE from 'three';
import {EX, TOTAL} from './example.js';

export const X0 = -30, X1 = 34, BR = 4;              // block ends, start of the bridge
const SPAN = EX.span.schedule[0] * EX.span.schedule[1], BE = BR + SPAN;
const CUT = [-25, -9];                                // the piece of road that opens
const HALF = 5, SLOPE = 1.5, GROUND = 8.5;
export const C = {schedule: 0xa9cdf7, estimate: 0xffc32b, missing: 0xff4b3e};

const std = (color, o = {}) => new THREE.MeshStandardMaterial({color, roughness: .85, ...o});

// cross-section of a layer, wider at the bottom, extruded along the road. Height 1, scaled when drawn.
function bed(x0, x1, topDepth, height, mat) {
  const w = (d) => HALF + .5 + d * SLOPE;
  const s = new THREE.Shape([[-w(topDepth + height), 0], [w(topDepth + height), 0], [w(topDepth), 1], [-w(topDepth), 1]].map((p) => new THREE.Vector2(...p)));
  const g = new THREE.ExtrudeGeometry(s, {depth: x1 - x0, bevelEnabled: false});
  g.rotateY(Math.PI / 2); g.translate(x0, 0, 0);
  const m = new THREE.Mesh(g, mat);
  m.castShadow = m.receiveShadow = true;
  return m;
}
function box(w, h, d, mat, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.set(x, y, z); m.castShadow = m.receiveShadow = true;
  return m;
}
function marks(x0, x1, y) {
  const g = new THREE.Group(), white = std(0xe9edf2, {emissive: 0x8a93a0, emissiveIntensity: .4}), yel = std(0xffc32b, {emissive: 0xa87400, emissiveIntensity: .4});
  for (const z of [-4.7, 4.7]) g.add(box(x1 - x0, .03, .14, white, (x0 + x1) / 2, y, z));
  for (const z of [-.16, .16]) g.add(box(x1 - x0, .03, .12, yel, (x0 + x1) / 2, y, z));
  for (let x = Math.ceil(x0 / 4) * 4; x + 2 <= x1; x += 4) for (const z of [-2.5, 2.5]) g.add(box(2, .03, .13, white, x + 1, y, z));
  g.traverse((o) => { o.castShadow = false; });
  return g;
}

export function createRoad() {
  const root = new THREE.Group();
  const soil = std(0x4a3a2b), grass = std(0x2c4a2c), asphalt = std(0x252a33, {roughness: .7}), concrete = std(0x9aa3ae), steel = std(0xb9c3cf, {roughness: .4, metalness: .5});

  // ground, with the stream cut out of it
  const line = [[X0, -4.4], [X1, -4.4], [X1, 0], [BE + .6, 0], [BE - 3.4, -3.6], [BR + 3.4, -3.6], [BR - .6, 0], [X0, 0]].map((p) => new THREE.Vector2(...p));
  const ground = new THREE.Mesh(new THREE.ExtrudeGeometry(new THREE.Shape(line), {depth: 2 * GROUND, bevelEnabled: false}), [soil, grass]);
  ground.position.z = -GROUND; ground.receiveShadow = true; root.add(ground);
  root.add(box(SPAN - 5.2, .1, 2 * GROUND - .02, new THREE.MeshStandardMaterial({color: 0x1c5e8c, roughness: .15, metalness: .2}), (BR + BE) / 2, -2.75, 0));

  // the road that stays closed
  for (const [a, b] of [[X0, CUT[0]], [CUT[1], BR], [BE, X1]]) {
    const m = bed(a, b, 0, TOTAL - .06, soil); m.scale.y = TOTAL - .06; root.add(m);
    root.add(box(b - a, .06, 2 * HALF + .6, asphalt, (a + b) / 2, TOTAL - .03, 0), marks(a, b, TOTAL + .01));
  }

  // the piece that opens into its layers
  const mid = (CUT[0] + CUT[1]) / 2, layers = [];
  let depth = TOTAL;
  for (const [name, mm, colour] of EX.layers) {
    const h = mm / 1000; depth -= h;
    const wrong = name === EX.layer.name;
    const mats = wrong ? [std(colour), std(colour)] : [std(colour)];
    const parts = wrong ? [bed(CUT[0], mid, depth, h, mats[0]), bed(mid, CUT[1], depth, h, mats[1])] : [bed(CUT[0], CUT[1], depth, h, mats[0])];
    const group = new THREE.Group(); group.add(...parts); root.add(group);
    layers.push({name, h, parts, mats, group, colour: new THREE.Color(colour), wrong});
  }
  const top = marks(CUT[0], CUT[1], 0); root.add(top);

  // bridge: the deck as Schedule B has it, and the estimate's as an outline
  const deckOf = ([n, each], mats, ghost) => {
    const g = new THREE.Group(), L = n * each;
    g.add(box(L, .45, 2 * HALF + 1.4, mats[0], L / 2, TOTAL - .28, 0));
    if (!ghost) {
      g.add(box(L, .06, 2 * HALF + .6, mats[1], L / 2, TOTAL - .03, 0), marks(0, L, TOTAL + .01));
      for (const z of [-4, -1.35, 1.35, 4]) for (let i = 0; i < n; i++) g.add(box(each - .25, .75, .5, mats[0], (i + .5) * each, TOTAL - .85, z));
      for (const z of [-5.55, 5.55]) g.add(box(L, .75, .22, mats[0], L / 2, TOTAL + .35, z));
    }
    g.position.x = BR;
    return g;
  };
  const deck = deckOf(EX.span.schedule, [concrete, asphalt]); root.add(deck);
  const deckGlow = []; deck.traverse((o) => { if (o.material === concrete) { o.material = concrete.clone(); deckGlow.push(o.material); } });
  for (const x of [BR - .5, BE + .5]) root.add(box(1.2, TOTAL + 1.6, 2 * HALF + 1.4, concrete, x, (TOTAL - 1.6) / 2 - .32, 0));
  for (let i = 1; i < EX.span.schedule[0]; i++) {
    const x = BR + i * EX.span.schedule[1];
    root.add(box(1.1, .5, 10, concrete, x, TOTAL - 1.5, 0));
    for (const z of [-3, 3]) { const p = new THREE.Mesh(new THREE.CylinderGeometry(.5, .5, 3.6, 24), concrete); p.position.set(x, -2.1, z); p.castShadow = true; root.add(p); }
  }
  const ghostMat = new THREE.MeshBasicMaterial({color: C.estimate, transparent: true, opacity: 0, depthWrite: false});
  const edgeMat = new THREE.LineBasicMaterial({color: C.estimate, transparent: true, opacity: 0});
  const ghost = new THREE.Group(), [gn, ge] = EX.span.estimate;
  for (let i = 0; i < gn; i++) {
    const b = new THREE.Mesh(new THREE.BoxGeometry(ge - .15, .95, 2 * HALF + 2), ghostMat); b.position.set(BR + (i + .5) * ge, TOTAL + .12, 0);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(b.geometry), edgeMat); e.position.copy(b.position); ghost.add(b, e);
  }
  root.add(ghost);

  // guard rail on the near side: the part the estimate pays for, and the part it leaves out
  const RAIL = [X0 + .5, BR - .5], counted = Math.round((RAIL[1] - RAIL[0]) / 2 * EX.rail.estimate / EX.rail.schedule);
  const paid = steel.clone(), left = steel.clone(), rails = new THREE.Group();
  const posts = Math.floor((RAIL[1] - RAIL[0]) / 2), split = RAIL[0] + counted * 2;
  for (let i = 0; i <= posts; i++) rails.add(box(.14, 1, .14, i <= counted ? paid : left, RAIL[0] + i * 2, TOTAL + .4, 5.35));
  rails.add(box(split - RAIL[0], .34, .1, paid, (RAIL[0] + split) / 2, TOTAL + .72, 5.46), box(RAIL[1] - split, .34, .1, left, (split + RAIL[1]) / 2, TOTAL + .72, 5.46));
  root.add(rails);

  // lights, trees, a kilometre stone and traffic
  const lamp = new THREE.MeshBasicMaterial({color: 0xffd9a0}), dynamic = [];
  for (const x of [-27, -6, 29]) {
    root.add(box(.16, 6.2, .16, steel, x, TOTAL + 3.1, -5.9), box(.1, .1, 2, steel, x, TOTAL + 6.2, -4.95), box(.5, .1, .9, lamp, x, TOTAL + 6.1, -4));
    const l = new THREE.SpotLight(0xffc27a, 190, 26, 1.05, .9, 1.6); l.position.set(x, TOTAL + 6, -4); l.target.position.set(x, 0, -.5); root.add(l, l.target);
  }
  const leaf = [std(0x2f5a2c), std(0x3d6b31)], bark = std(0x4b3626), ico = new THREE.IcosahedronGeometry(1, 2);
  const rnd = (i) => { const s = Math.sin(i * 91.7) * 43758.5; return s - Math.floor(s); };
  [-28, -23, -18.5, -13, -8, -2.5, 27, 32].forEach((x, i) => {
    const g = new THREE.Group(); g.add(box(.25, 1.6, .25, bark, 0, .8, 0));
    for (let k = 0; k < 9; k++) {
      const a = k * 2.4, m = new THREE.Mesh(ico, leaf[(i + k) % 2]), r = .55 + .35 * rnd(i * 9 + k);
      m.position.set(Math.cos(a) * .65 * (k ? 1 : 0), 1.9 + rnd(k + i) * 1.2, Math.sin(a) * .5 * (k ? 1 : 0)); m.scale.setScalar(r); m.castShadow = true; g.add(m);
    }
    g.position.set(x, 0, -7.6); g.scale.setScalar(.85 + .5 * rnd(i)); root.add(g);
  });
  root.add(box(.25, .9, .7, std(0xf2f4f6), -2, .45, 7.4), box(.27, .3, .72, std(C.estimate), -2, 1.02, 7.4));
  const red = new THREE.MeshBasicMaterial({color: 0xff3524}), head = new THREE.MeshBasicMaterial({color: 0xfff0d0}), glass = std(0x0c1118, {roughness: .15}), tyre = std(0x0e1013);
  const vehicle = (len, h, colour, cab) => {
    const g = new THREE.Group(), paint = std(colour, {roughness: .35});
    if (cab) g.add(box(len * .72, h, 2.3, std(0xd7dde4), -len * .12, h / 2 + .7, 0), box(len * .2, h * .78, 2.2, paint, len * .38, h * .39 + .6, 0), box(.08, h * .3, 1.9, glass, len * .485, h * .55 + .6, 0));
    else g.add(box(len, .62, 1.75, paint, 0, .62, 0), box(len * .52, .5, 1.55, glass, -len * .04, 1.15, 0), box(len * .42, .06, 1.5, paint, -len * .05, 1.42, 0));
    for (const x of [-.32, .32]) for (const z of [-.85, .85]) { const w = new THREE.Mesh(new THREE.CylinderGeometry(.36, .36, .25, 18), tyre); w.rotation.x = Math.PI / 2; w.position.set(len * x, .36, z * (cab ? 1.2 : 1)); g.add(w); }
    for (const z of [-.6, .6]) g.add(box(.06, .16, .34, head, len / 2 + .02, .72, z), box(.06, .16, .34, red, -len / 2 - .02, .78, z));
    root.add(g);
    return g;
  };
  // seen along +x, left of the centre line is -z
  dynamic.push([vehicle(4.1, 1.4, 0xb3261e), -1.4, 1, 0, 8.5], [vehicle(8.6, 2.5, 0x1f5fa8, true), -3.6, 1, 30, 6.5],
    [vehicle(4.2, 1.4, 0xe4e8ec), 1.4, -1, 12, 8], [vehicle(8.2, 2.6, 0xd98a14, true), 3.6, -1, 44, 6]);

  const corners = layers.map(() => new THREE.Vector3());
  const anchors = {schedule: new THREE.Vector3(), estimate: new THREE.Vector3(), missing: new THREE.Vector3(split + 2, TOTAL + 1.1, 5.4)};
  const glow = (m, colour, k) => { m.emissive.set(colour); m.emissiveIntensity = k; };

  function update({layers: L, bridge: B, rail: R, time}) {
    let y = .0;
    const grow = 1 + 3 * L, gap = 1.15 * L;
    layers.forEach((l, i) => {
      l.group.position.y = y;
      l.parts.forEach((p, k) => {
        const mm = l.wrong && k ? THREE.MathUtils.lerp(EX.layer.schedule, EX.layer.estimate, Math.min(1, L * 1.5)) : l.h * 1000;
        p.scale.y = mm / 1000 * grow;
      });
      if (l.wrong) {
        [C.schedule, C.estimate].forEach((c, k) => { l.mats[k].color.copy(l.colour).lerp(new THREE.Color(c), L * .9); });
        anchors.schedule.set((CUT[0] + mid) / 2, y + l.h * grow * .6, HALF + 1.4);
        if (L > 0) anchors.estimate.set((mid + CUT[1]) / 2, y + EX.layer.estimate / 1000 * grow * .6, HALF + 1.4);
      }
      corners[i].set(CUT[1], y + l.h * grow * .5, HALF + 1);
      y += l.h * grow + (i < layers.length - 1 ? gap : 0);
    });
    top.position.y = y + .01;
    deck.position.y = 4.4 * B;
    deckGlow.forEach((m) => glow(m, C.schedule, .22 * B));
    ghostMat.opacity = .42 * B; edgeMat.opacity = B; ghost.visible = B > .01;
    if (B > 0) { anchors.schedule.set(BR + SPAN / 2, TOTAL + 4.4 * B + .8, 5.6); anchors.estimate.set(BR + gn * ge - 4, TOTAL + .2, 6); }
    paid.color.set(0xb9c3cf).lerp(new THREE.Color(C.estimate), R); glow(paid, C.estimate, .55 * R);
    left.color.set(0xb9c3cf).lerp(new THREE.Color(C.missing), R); glow(left, C.missing, .75 * R);
    if (R > 0) anchors.estimate.set((RAIL[0] + split) / 2, TOTAL + 1.1, 5.4);
    const open = Math.max(L, B);
    for (const [g, z, way, start, v] of dynamic) {
      const len = X1 - X0 - 9, s = (start + time * v) % len, x = way > 0 ? X0 + 4.5 + s : X1 - 4.5 - s;
      const edge = Math.min(1, Math.min(s, len - s) / 3) * (1 - open);
      g.position.set(x, TOTAL, z); g.rotation.y = way > 0 ? 0 : Math.PI; g.scale.setScalar(Math.max(.001, edge)); g.visible = edge > .02;
    }
  }
  return {root, update, anchors, corners};
}
