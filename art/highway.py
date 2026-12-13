"""Night highway on the home page. Everything is built from code, no outside models or photos.

blender -b -P art/highway.py -- still out.png 2880 1800 128
blender -b -P art/highway.py -- loop out_folder 1920 1200 32      (144 frames, 6 s, seamless)
"""
import math
import os
import random
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

mode, out, W, H, S = sys.argv[sys.argv.index("--") + 1:]
W, H, S = int(W), int(H), int(S)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
random.seed(4)
FOG = (.013, .034, .10)


def rx(y): return 34 * math.sin(y / 62 + .5) + 10 * math.sin(y / 27) - 6
def rz(y): return 13 + 3 * math.sin(y / 70)
def heading(y): return -math.atan((rx(y + .1) - rx(y - .1)) / .2)


def ground(x, y):
    n = noise.fractal(Vector((x / 75, y / 75, 3)), 1.0, 2.0, 6)
    d = abs(x - rx(y))
    h = 9 + n * 17 + min(46, max(0, d - 26) ** 1.2 * .15) * (1 - .45 * min(1, max(0, y) / 300)) + max(0, y - 330) * .10 * (1 + n)
    z = rz(y) - .7
    if h > z:       # cut the hill back to the road
        t = min(1, max(0, (d - 6.5) / 15))
        h = z + (h - z) * t * t * (3 - 2 * t)
    return h


def material(name, colour, rough=.8, emit=0, attr=False, bump=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, link = m.node_tree.nodes, m.node_tree.links.new
    n.clear()
    b = n.new("ShaderNodeBsdfPrincipled")
    b.inputs["Roughness"].default_value = rough
    b.inputs["Base Color"].default_value = (*colour, 1)
    if attr:
        a = n.new("ShaderNodeAttribute")
        a.attribute_name = "Col"
        link(a.outputs["Color"], b.inputs["Base Color"])
    if emit:
        b.inputs["Emission Color"].default_value = (*colour, 1)
        b.inputs["Emission Strength"].default_value = emit
    if bump:
        t, p = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeBump")
        t.inputs["Scale"].default_value = bump
        t.inputs["Detail"].default_value = 6
        p.inputs["Strength"].default_value = .5
        link(t.outputs[0], p.inputs["Height"])
        link(p.outputs[0], b.inputs["Normal"])
    fog, cam, rng, mix, end = (n.new("ShaderNode" + k) for k in ("Emission", "CameraData", "MapRange", "MixShader", "OutputMaterial"))
    fog.inputs[0].default_value = (*FOG, 1)
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value, rng.inputs["To Max"].default_value = 110, 700, .9
    link(cam.outputs["View Distance"], rng.inputs["Value"])
    link(rng.outputs[0], mix.inputs[0]); link(b.outputs[0], mix.inputs[1]); link(fog.outputs[0], mix.inputs[2]); link(mix.outputs[0], end.inputs[0])
    return m


def add(name, verts, faces, mats, smooth=False, face_mat=None, link=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in mats if isinstance(mats, (list, tuple)) else [mats]:
        me.materials.append(m)
    if face_mat:
        me.polygons.foreach_set("material_index", face_mat)
    if smooth:
        me.shade_smooth()
    if not link:
        return me
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    return o


class Kit:
    """Collects boxes, cylinders and profiles into one mesh."""
    def __init__(self): self.v, self.f, self.m, self.mats = [], [], [], []

    def put(self, v, f, m):
        if m not in self.mats: self.mats.append(m)
        b = len(self.v)
        self.v += v
        self.f += [tuple(i + b for i in q) for q in f]
        self.m += [self.mats.index(m)] * len(f)

    def box(self, c, s, m):
        v = [(c[0] + s[0] * i / 2, c[1] + s[1] * j / 2, c[2] + s[2] * k / 2) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        self.put(v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], m)

    def tube(self, a, b, r, m, n=10):
        a, b = Vector(a), Vector(b)
        q = (b - a).to_track_quat("Z", "Y")
        ring = [q @ Vector((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0)) for i in range(n)]
        v = [tuple(a + p) for p in ring] + [tuple(b + p) for p in ring]
        self.put(v, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n))[::-1], tuple(range(n, 2 * n))], m)

    def profile(self, pts, w, m):
        """Side outline (along y, z) stretched across x."""
        n = len(pts)
        v = [(-w / 2, *p) for p in pts] + [(w / 2, *p) for p in pts]
        self.put(v, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n))[::-1], tuple(range(n, 2 * n))], m)

    def mesh(self, name): return add(name, self.v, self.f, self.mats, face_mat=self.m, link=False)
    def object(self, name): return add(name, self.v, self.f, self.mats, face_mat=self.m)


# ---- land
nx, ny = 520, 660
xs, ys = np.linspace(-260, 260, nx), np.linspace(-90, 620, ny)
verts = [(x, y, ground(x, y)) for y in ys for x in xs]
faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(ny - 1) for i in range(nx - 1)]
land = add("land", verts, faces, material("land", (.2, .4, .1), .95, attr=True, bump=1.2), True)
colour = []
for x, y, z in verts:
    k, p = .5 + .5 * noise.noise(Vector((x / 16, y / 16, 9))), .5 + .5 * noise.noise(Vector((x / 50, y / 50, 2)))
    c = [a * (1 - k) + b * k for a, b in zip((.085, .17, .05), (.22, .30, .085))]
    if p > .62: c = [a * .5 + b * .5 for a, b in zip(c, (.42, .36, .15))]
    if abs(x - rx(y)) < 9: c = [.21, .18, .12]
    colour += [*c, 1]
land.data.color_attributes.new("Col", "FLOAT_COLOR", "POINT").data.foreach_set("color", colour)

# ---- road
asphalt = material("asphalt", (.05, .055, .065), .62, bump=9)
white = material("white", (.9, .9, .88), .6, emit=.45)
yellow = material("yellow", (.95, .58, .04), .6, emit=.45)
concrete = material("concrete", (.50, .49, .46), .8)
steel = material("steel", (.55, .58, .62), .35)
dark = material("dark", (.02, .022, .026), .6)


def strip(name, off, w, dz, m, y0=-90, y1=600, dash=None, thick=0):
    v, f = [], []
    for a, b in [(y0, y1)] if not dash else [(a, a + dash[0]) for a in np.arange(y0, y1, dash[1])]:
        n, base = max(2, int((b - a) / 1.5) + 1), len(v)
        for i, y in enumerate(np.linspace(a, b, n)):
            t = heading(y)
            for s in (off - w / 2, off + w / 2): v.append((rx(y) + math.cos(t) * s, y + math.sin(t) * s, rz(y) + dz))
            if i: k = base + 2 * i; f.append((k - 2, k - 1, k + 1, k))
    o = add(name, v, f, m)
    if thick: o.modifiers.new("s", "SOLIDIFY").thickness = thick


strip("deck", 0, 11.6, -.02, concrete, thick=.9)
for s in (-1, 1):
    strip("lane", s * 3, 4.9, .03, asphalt)
    strip("edge", s * 5.2, .12, .06, white)
    strip("inner", s * .82, .12, .06, yellow)
    strip("dash", s * 3, .12, .06, white, dash=(2.0, 6))
    strip("kerb", s * 5.72, .2, .32, concrete, thick=.4)
    strip("rail", s * 5.72, .07, .78, steel, thick=.24)
strip("median", 0, .4, .42, concrete, thick=.5)


def place(x, y, off, along=0.0):
    t = heading(y)
    return Matrix.Translation((rx(y) + math.cos(t) * off - math.sin(t) * along, y + math.sin(t) * off + math.cos(t) * along, rz(y))) @ Matrix.Rotation(t, 4, "Z")


def instance(name, mesh, matrix):
    o = bpy.data.objects.new(name, mesh)
    o.matrix_world = matrix
    scene.collection.objects.link(o)
    return o


k = Kit(); k.box((0, 0, .5), (.08, .1, .62), steel); post = k.mesh("post")
reflect = material("reflect", (1, .5, .05), emit=2.5)
k = Kit(); k.box((0, 0, .95), (.1, .05, .1), reflect); eye = k.mesh("eye")
for i, y in enumerate(np.arange(-88, 330, 2.0)):
    for s in (-1, 1):
        instance("post", post, place(0, y, s * 5.72))
        if i % 4 == 0: instance("eye", eye, place(0, y - .1, s * 5.72))
for y in np.arange(-80, 590, 15):       # piers where the valley falls away
    low = ground(rx(y), y)
    if rz(y) - low > 1.4:
        k = Kit(); h = rz(y) - low + 2
        for s in (-2.6, 2.6): k.tube((s, 0, -1.3), (s, 0, -h), .62, concrete, 18)
        k.box((0, 0, -1.25), (9.4, 1.5, .85), concrete)
        k.object("pier").matrix_world = place(0, y, 0)

# ---- flyover
Y0 = 128
t = place(0, Y0, 0)
k = Kit()
k.box((0, 0, 6.9), (46, 5.2, .8), concrete); k.box((0, 0, 7.32), (46, 4.4, .06), asphalt); k.box((0, 0, 7.37), (46, .1, .02), white)
for s in (-1, 1):
    k.box((0, s * 2.45, 7.75), (46, .16, .75), concrete)
    k.box((s * 7.4, 0, 2.5), (1.1, 3.4, 8.2), concrete); k.box((s * 7.4, 0, 6.2), (1.6, 4.8, .7), concrete)
    k.box((s * 21, 0, 1.5), (5, 5.4, 10.4), concrete)
k.object("flyover").matrix_world = t

# ---- overhead sign
sign = material("sign", (.01, .17, .075), .5, emit=.55)
k = Kit()
for s in (-6.2, 0): k.tube((s, 0, 0), (s, 0, 7.2), .13, steel)
for z in (6.2, 7.2): k.tube((-6.2, 0, z), (0, 0, z), .09, steel)
for c, w in ((-4.45, 2.9), (-1.35, 2.6)):
    k.box((c, -.16, 6.7), (w, .08, 1.9), white); k.box((c, -.21, 6.7), (w - .12, .05, 1.78), sign)
    k.box((c - w * .18, -.25, 7.15), (w * .45, .03, .2), white); k.box((c - w * .1, -.25, 6.75), (w * .6, .03, .14), white)
    k.box((c, -.25, 6.2), (.1, .03, .42), white)
    k.put([(c - .22, -.26, 6.36), (c + .22, -.26, 6.36), (c, -.26, 6.62)], [(0, 1, 2)], white)
k.object("gantry").matrix_world = place(0, 22, 0)

# ---- kilometre stones
k = Kit(); k.box((0, 0, .35), (.6, .22, .9), white)
k.profile([(-.11, .8), (.11, .8), (.11, 1.0), (.05, 1.13), (-.05, 1.13), (-.11, 1.0)], .6, yellow)
stone = k.mesh("stone")
for y in range(-56, 200, 32): instance("stone", stone, place(0, y, -6.4))

# ---- street lights
lamp = material("lamp", (1, .78, .48), emit=26)
k = Kit(); k.tube((0, 0, 0), (0, 0, 6.6), .075, steel)
for s in (-1, 1):
    pts = [(0, 6.2), (.25, 6.9), (.8, 7.25), (1.7, 7.32)]
    for a, b in zip(pts, pts[1:]): k.tube((s * a[0], 0, a[1]), (s * b[0], 0, b[1]), .05, steel)
    k.box((s * 2.0, 0, 7.32), (.85, .26, .1), dark); k.box((s * 2.0, 0, 7.26), (.7, .2, .03), lamp)
pole = k.mesh("pole")
for y in np.arange(-84, 420, 14):
    if abs(y - Y0) < 4: continue
    m = place(0, y, 0)
    instance("pole", pole, m)
    for s in (-1, 1):
        l = bpy.data.lights.new("street", "SPOT")
        l.energy, l.color, l.spot_size, l.spot_blend, l.shadow_soft_size = 1500, (1, .68, .34), 2.45, .9, .35
        o = bpy.data.objects.new("street", l)
        o.matrix_world = m @ Matrix.Translation((s * 2.0, 0, 7.15))
        scene.collection.objects.link(o)

# ---- trees: many small leaf clumps around a trunk
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1)
ico = bpy.context.object
iv, iface = [v.co.copy() for v in ico.data.vertices], [tuple(p.vertices) for p in ico.data.polygons]
bpy.data.objects.remove(ico)
bark = material("bark", (.12, .075, .045), .9)
leaves = [material(f"leaf{i}", c, .75) for i, c in enumerate([(.045, .13, .03), (.07, .17, .035), (.035, .10, .04), (.11, .19, .04)])]
trees = []
for kind in range(12):
    k, r = Kit(), random.Random(kind)
    tall = kind % 4 == 3
    k.tube((0, 0, -.6), (0, 0, 1.5), .13, bark, 7)
    for i in range(34 if tall else 46):
        a, u = r.uniform(0, 6.283), r.uniform(-.75, 1)
        w = math.sqrt(1 - min(1, abs(u)) ** 2)
        c = Vector((math.cos(a) * w * 1.15, math.sin(a) * w * 1.15, 2.1 + u * .95)) if not tall else Vector((math.cos(a) * w * .62, math.sin(a) * w * .62, 2.6 + u * 1.9))
        s = r.uniform(.30, .52)
        k.put([tuple(c + v * s * (1 + .28 * noise.noise(v * 2.4 + c * 3))) for v in iv], iface, leaves[(kind + (i % 5 == 0)) % 4])
    me = k.mesh("tree")
    me.shade_smooth()
    trees.append(me)
n = 0
while n < 14000:
    x, y = random.uniform(-230, 230), -72 + 620 * random.random() ** 1.5
    d = abs(x - rx(y))
    if d < 10 or noise.noise(Vector((x / 34, y / 34, 5))) < random.uniform(-.12, .3): continue
    if abs(y - Y0) < 7 and d < 26: continue
    if -118 < x < -52 and 62 < y < 128 and random.random() < .9: continue
    z = ground(x, y)
    if d < 14 and z > rz(y) - 3: continue
    s = random.uniform(.65, 1.5)
    instance("tree", trees[random.randrange(12)], Matrix.Translation((x, y, z)) @ Matrix.Rotation(random.uniform(0, 6.28), 4, "Z") @ Matrix.Diagonal((s, s, s * random.uniform(.9, 1.2), 1)))
    n += 1

# ---- village
window = material("window", (1, .62, .26), emit=7)
walls = [material(f"wall{i}", c) for i, c in enumerate([(.55, .50, .42), (.42, .46, .52), (.56, .42, .34)])]
roof = material("roof", (.26, .10, .07))
for i in range(46):
    x, y = random.uniform(-92, -50), random.uniform(62, 126)
    k, w, d, h = Kit(), random.uniform(2.2, 4), random.uniform(2.4, 4), random.uniform(1.7, 3.4)
    k.box((0, 0, h / 2 - .5), (w, d, h + 1), walls[i % 3])
    if i % 3: k.put([(-w * .58, -d * .58, h), (w * .58, -d * .58, h), (w * .58, d * .58, h), (-w * .58, d * .58, h), (-w * .58, 0, h + 1), (w * .58, 0, h + 1)],
                    [(0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)], roof)
    for a in (-.26, .26):
        if random.random() < .8: k.box((w * a, -d / 2 - .02, h * .55), (.5, .05, .6), window)
        if random.random() < .7: k.box((w / 2 + .02, d * a, h * .55), (.05, .5, .6), window)
    k.object("house").matrix_world = Matrix.Translation((x, y, ground(x, y))) @ Matrix.Rotation(random.uniform(-.5, .5), 4, "Z")

# ---- traffic. India drives on the left: the left carriageway moves away from the camera.
glass = material("glass", (.02, .03, .045), .1)
tail, head = material("tail", (1, .035, .02), emit=16), material("head", (1, .90, .72), emit=34)
lit = material("cabin", (.95, .85, .62), emit=2.2)


def wheels(k, ys, w, r):
    for y in ys:
        for s in (-1, 1): k.tube((s * w / 2 - .1, y, r), (s * w / 2 + .1, y, r), r, dark, 14)


def car(c):
    k, m = Kit(), material("paint", c, .25)
    k.profile([(-1.45, .28), (1.42, .28), (1.47, .55), (1.35, .68), (.62, .80), (-1.1, .82), (-1.46, .72)], 1.16, m)
    k.profile([(-1.02, .80), (.62, .78), (.12, 1.14), (-.72, 1.15)], 1.02, glass)
    k.profile([(-.74, 1.13), (.14, 1.12), (.08, 1.18), (-.68, 1.19)], 1.0, m)
    wheels(k, (-.9, .92), 1.08, .24)
    for s in (-.42, .42): k.box((s, 1.46, .56), (.24, .06, .11), head); k.box((s, -1.47, .62), (.24, .06, .10), tail)
    return k.mesh("car"), 1.47


def truck(c, b):
    k, m, q = Kit(), material("cab", c, .35), material("load", b, .55)
    k.box((0, -.75, .55), (1.3, 5.2, .22), dark)
    k.box((0, -1.0, 1.65), (1.44, 4.7, 2.0), q)
    for y in np.arange(-3.1, 1.2, .6): k.box((0, y, 1.65), (1.5, .07, 2.0), q)
    k.profile([(1.55, .4), (2.85, .4), (2.85, 1.2), (2.6, 2.05), (1.55, 2.1)], 1.36, m)
    k.profile([(2.2, 1.28), (2.87, 1.26), (2.68, 1.88), (2.2, 1.9)], 1.2, glass)
    wheels(k, (-2.6, -1.9, 2.2), 1.28, .36)
    for s in (-.48, .48): k.box((s, 2.88, .66), (.24, .06, .14), head); k.box((s, -3.37, .62), (.22, .06, .13), tail)
    return k.mesh("truck"), 2.88


def bus(c):
    k, m = Kit(), material("bus", c, .35)
    k.profile([(-3.3, .35), (3.2, .35), (3.3, 1.0), (3.15, 2.2), (-3.3, 2.25)], 1.44, m)
    k.box((0, -.15, 1.62), (1.47, 5.7, .55), lit); k.box((0, 3.2, 1.55), (1.25, .12, .85), glass)
    for y in np.arange(-2.6, 2.7, .95): k.box((0, y, 1.62), (1.49, .1, .6), m)
    wheels(k, (-2.1, 2.1), 1.36, .36)
    for s in (-.5, .5): k.box((s, 3.31, .72), (.26, .06, .14), head); k.box((s, -3.32, .75), (.22, .06, .16), tail)
    return k.mesh("bus"), 3.3


kinds = [car((.75, .76, .78)), truck((.85, .36, .03), (.12, .24, .46)), car((.55, .03, .025)), car((.04, .12, .36)), bus((.62, .10, .05)),
         car((.82, .82, .80)), truck((.10, .26, .48), (.62, .60, .56)), car((.09, .10, .11))]
# Every lane repeats after 72 units and moves exactly that far in one loop, so the last frame meets the first.
LOOP, FRAMES = 72.0, 144
lanes = [(-4.15, 1, [(0, 1), (17, 5), (41, 4), (58, 0)]), (-1.95, 1, [(8, 2), (30, 3), (52, 7)]),
         (1.95, -1, [(4, 0), (26, 7), (47, 2)]), (4.15, -1, [(14, 6), (33, 3), (55, 5)])]
fleet = []
for off, way, cars in lanes:
    for start, kind in cars:
        for rep in range(-2, 6):
            mesh, front = kinds[kind]
            o = bpy.data.objects.new("vehicle", mesh)
            scene.collection.objects.link(o)
            beam = None
            if rep < 4:
                l = bpy.data.lights.new("beam", "SPOT")
                l.energy, l.color, l.spot_size, l.spot_blend, l.shadow_soft_size = 900, (1, .88, .68), 1.0, .8, .12
                beam = bpy.data.objects.new("beam", l)
                scene.collection.objects.link(beam)
            fleet.append((o, beam, off, way, start + rep * LOOP, front))


def traffic(frame):
    for o, beam, off, way, start, front in fleet:
        y = start + way * LOOP * frame / FRAMES
        m = place(0, y, off) @ (Matrix.Rotation(math.pi, 4, "Z") if way < 0 else Matrix()) @ Matrix.Translation((0, 0, .04))
        o.matrix_world = m
        if beam: beam.matrix_world = m @ Matrix.Translation((0, front + .15, .62)) @ Matrix.Rotation(math.radians(82), 4, "X")


# ---- sky, moonlight, camera
w = bpy.data.worlds.new("w")
scene.world = w
w.use_nodes = True
nt = w.node_tree
bg = next(x for x in nt.nodes if x.type == "BACKGROUND")
co, xyz, ramp = (nt.nodes.new("ShaderNode" + a) for a in ("TexCoord", "SeparateXYZ", "ValToRGB"))
nt.links.new(co.outputs["Generated"], xyz.inputs[0]); nt.links.new(xyz.outputs["Z"], ramp.inputs[0]); nt.links.new(ramp.outputs[0], bg.inputs[0])
e = ramp.color_ramp.elements
e[0].color, e[0].position, e[1].color, e[1].position = (.020, .050, .135, 1), 0, (.003, .008, .030, 1), .42
bg.inputs[1].default_value = .75
l = bpy.data.lights.new("moon", "SUN")
l.energy, l.color, l.angle = 1.15, (.45, .62, 1), .02
o = bpy.data.objects.new("moon", l)
o.rotation_euler = (math.radians(58), 0, math.radians(-62))
scene.collection.objects.link(o)
c = bpy.data.cameras.new("c")
c.lens, c.clip_end = 30, 3000
cam = bpy.data.objects.new("c", c)
cam.location = (rx(-40) + 30, -72, 44)
cam.rotation_euler = (Vector((2, 90, 34.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(cam)
scene.camera = cam

r = scene.render
r.engine = "CYCLES"
p = bpy.context.preferences.addons["cycles"].preferences
p.compute_device_type = "CUDA"
p.get_devices()
for d in p.devices: d.use = d.type == "CUDA"
cy = scene.cycles
cy.device, cy.samples, cy.use_denoising, cy.denoiser, cy.max_bounces = "GPU", S, True, "OPENIMAGEDENOISE", 4
cy.denoising_use_gpu = True
cy.use_adaptive_sampling = False
cy.use_animated_seed = False        # the still parts of the picture stay perfectly still
r.use_persistent_data = True
scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure = "AgX", "AgX - Medium High Contrast", .6
r.resolution_x, r.resolution_y = W, H
if mode == "still":
    traffic(0)
    r.filepath = os.path.abspath(out)
    bpy.ops.render.render(write_still=True)
else:
    for i in range(FRAMES):
        name = os.path.join(os.path.abspath(out), f"{i:03d}.png")
        if os.path.exists(name): continue
        traffic(i)
        r.filepath = name
        bpy.ops.render.render(write_still=True)
