"""Blender half of the drawing build: renders raw passes of the house and its machines.

Run by ``build.py``, never by the service:

    blender -b house.blend --python-exit-code 1 -P scene.py -- OUT_DIR JOBS_JSON

The model is only read. Everything here is in feet in the model's own axes (+X southeast,
+Y northeast, street side at -Y, Z 0 at the first floor); the saved model is in metres.
Each job writes PNG passes at panel size (``lines``, ``body``, ``shade``) or, for things the
page has to pick out later, an index image, plus the pixel positions of named points.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
import tempfile

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

FT = 0.3048
SUPERSAMPLE = 4
# Depth in metres is rendered as a coarse part of the farthest distance and a fine part that
# repeats, because Blender's previews keep only about three digits. The camera stands at 150.
FARTHEST, REPEAT = 400.0, 4.0
GRADE = -2.05  # the lawn, a little below the first floor

# Detail too fine for one ink at panel size, and parts of the model that are not the house.
FINE = ("cable", "seams", "Frame in", "Trim", "soffit", "flues", "planting", "coals", "caps",
        "Gutter", "curb", "Ridge", "posts", "Roof deck boards", "railing", "Guard", "planter")
NOT_HOUSE = ("Ceilings", "Built-ins", "Stairs", "Lights")


def toward(azimuth: float, elevation: float) -> Vector:
    """Unit vector from the house toward a compass bearing; +Y is northeast."""
    r, e = math.radians(azimuth - 45), math.radians(elevation)
    return Vector((math.sin(r) * math.cos(e), math.cos(r) * math.cos(e), math.sin(e)))


def base_name(thing) -> str:
    return thing.name.split(".")[0]


def bounds(prefix: str) -> tuple[Vector, Vector]:
    """Lowest and highest corner, in feet, of every object whose name starts with `prefix`."""
    points = [o.matrix_world @ Vector(c) / FT for o in bpy.data.objects
              if o.type == "MESH" and o.name.startswith(prefix) for c in o.bound_box]
    if not points:
        raise SystemExit(f"The model has no {prefix!r}; the drawings can't be built from it.")
    return (Vector(tuple(min(p[i] for p in points) for i in range(3))),
            Vector(tuple(max(p[i] for p in points) for i in range(3))))


# ── The machines, as solid models ──────────────────────────────────────
#
# Rooms stand on y = 0 facing the viewer like the street side of the house, so one camera
# serves the house and every room taken out of it.

MARKS: dict[str, tuple[float, float, float]] = {}


def _object(name: str, bm) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.scale = (FT,) * 3
    bpy.context.scene.collection.objects.link(obj)
    return obj


def box(name, x0, y0, z0, x1, y1, z1, soft=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    place = Matrix.Translation(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    bmesh.ops.transform(bm, matrix=place @ Matrix.Diagonal((x1 - x0, y1 - y0, z1 - z0, 1)),
                        verts=bm.verts)
    if soft:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=soft, segments=3, affect="EDGES",
                        profile=0.5)
    return _object(name, bm)


def disc(name, x, y0, y1, z, r, sides=48):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=r, radius2=r,
                          depth=abs(y1 - y0))
    bmesh.ops.transform(bm, matrix=Matrix.Translation((x, (y0 + y1) / 2, z))
                        @ Matrix.Rotation(math.pi / 2, 4, "X"), verts=bm.verts)
    return _object(name, bm)


def ring(name, x, y0, y1, z, outer, inner, sides=48):
    bm = bmesh.new()
    loops = []
    for y, r in ((y0, outer), (y0, inner), (y1, inner), (y1, outer)):
        loops.append([bm.verts.new((x + r * math.cos(2 * math.pi * i / sides), y,
                                    z + r * math.sin(2 * math.pi * i / sides)))
                      for i in range(sides)])
    for a in range(4):
        b = (a + 1) % 4
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((loops[a][i], loops[a][j], loops[b][j], loops[b][i]))
    return _object(name, bm)


def tube(name, points, r):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", r, 3
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for p, q in zip(spline.points, points):
        p.co = (*q, 1)
    draft = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(draft)
    mesh = bpy.data.meshes.new_from_object(
        draft.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(draft)
    obj = bpy.data.objects.new(name, mesh)
    obj.scale = (FT,) * 3
    bpy.context.scene.collection.objects.link(obj)
    return obj


def face(machine: str, x, y, z, r) -> None:
    """Where the page writes on a machine: the centre, right and top of a circle on its front."""
    MARKS[f"{machine}-c"], MARKS[f"{machine}-r"] = (x, y, z), (x + r, y, z)
    MARKS[f"{machine}-u"] = (x, y, z + r)


def room_shell(w, d, h) -> None:
    """Floor and back wall. The page draws the open sides as a wire frame from these corners."""
    box("Room floor", -w / 2, 0, -0.22, w / 2, d, 0)
    box("Room wall", -w / 2, d, -0.22, w / 2, d + 0.2, h)
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                MARKS[f"box-{a}{b}{c}"] = ((-w / 2, w / 2)[a], (0, d + 0.2)[b], (-0.22, h)[c])


def front_loader(kind: str, x, y, *, drawer_left: bool) -> None:
    w, d, h = 2.3, 2.35, 3.3
    x0, door = x - w / 2, 1.46
    box(f"Body {kind}", x0, y, 0.1, x0 + w, y + d, h, 0.07)
    box(f"Foot {kind}", x0 + 0.12, y + 0.15, 0, x0 + w - 0.12, y + d - 0.1, 0.1)
    box(f"Panel {kind}", x0 + 0.1, y - 0.035, h - 0.62, x0 + w - 0.1, y + 0.02, h - 0.1)
    if drawer_left:
        box(f"Drawer {kind}", x0 + 0.18, y - 0.07, h - 0.54, x0 + 0.92, y, h - 0.18)
        knob, buttons, handle = 1.38, (1.72, 1.94), (x + 0.8, x + 1.02)
    else:
        box(f"Drawer {kind}", x0 + 1.5, y - 0.06, h - 0.5, x0 + 2.1, y, h - 0.22)
        knob, buttons, handle = 0.42, (0.78, 1.0, 1.22), (x - 1.02, x - 0.8)
    disc(f"Knob {kind}", x0 + knob, y - 0.16, y, h - 0.36, 0.15)
    for q in buttons:
        disc(f"Button {kind}", x0 + q, y - 0.08, y, h - 0.36, 0.065, sides=20)
    ring(f"Door ring {kind}", x, y - 0.2, y + 0.02, door, 0.98, 0.78)
    disc(f"Glass {kind}", x, y - 0.06, y + 0.02, door, 0.8)["pick"] = kind
    box(f"Handle {kind}", handle[0], y - 0.26, door - 0.16, handle[1], y - 0.12, door + 0.16, 0.03)
    face(kind, x, y - 0.21, door, 0.78)


def laundry() -> None:
    room_shell(5.9, 3.5, 5.3)
    front_loader("washer", -1.35, 0.55, drawer_left=True)
    front_loader("dryer", 1.35, 0.55, drawer_left=False)
    box("Counter", -2.75, 0.42, 3.42, 2.75, 3.5, 3.62)
    box("Shelf", -2.75, 2.6, 4.5, 2.75, 3.5, 4.62)
    box("Basket", -2.3, 1.2, 3.62, -1.0, 2.3, 4.2, 0.08)
    for i, (a, b) in enumerate(((0.3, 1.5), (0.38, 1.42), (0.34, 1.46))):
        box(f"Towel {i}", a, 1.2, 3.62 + 0.17 * i, b, 2.2, 3.79 + 0.17 * i, 0.05)


def kitchen() -> None:
    room_shell(5.9, 3.5, 5.3)
    y = 0.75
    box("Base left", -2.85, y, 0.3, -1.22, 3.5, 3.0)
    box("Base right", 1.22, y, 0.3, 2.85, 3.5, 3.0)
    box("Kick", -2.85, y + 0.25, 0, 2.85, 3.5, 0.3)
    box("Counter", -2.95, y - 0.12, 3.0, 2.95, 3.5, 3.18)
    for i, z in enumerate((0.42, 1.28, 2.14)):
        box(f"Drawer front {i}", -2.75, y - 0.06, z, -1.32, y, z + 0.76)
        box(f"Pull {i}", -2.35, y - 0.13, z + 0.58, -1.72, y - 0.06, z + 0.65)
    box("Door front", 1.32, y - 0.06, 0.42, 2.75, y, 2.9)
    box("Pull 3", 1.5, y - 0.13, 1.5, 1.57, y - 0.06, 2.6)
    box("Body dishwasher", -1.14, y - 0.02, 0.34, 1.14, 2.9, 2.96)
    box("Glass dishwasher", -1.1, y - 0.14, 0.36, 1.1, y, 2.08, 0.03)["pick"] = "dishwasher"
    box("Door top dishwasher", -1.1, y - 0.14, 2.08, 1.1, y, 2.42, 0.03)
    box("Panel dishwasher", -1.1, y - 0.12, 2.47, 1.1, y, 2.92)
    tube("Handle dishwasher", [(-0.85, y - 0.15, 2.26), (-0.85, y - 0.3, 2.26),
                               (0.85, y - 0.3, 2.26), (0.85, y - 0.15, 2.26)], 0.045)
    for i in range(3):
        disc(f"Button dishwasher {i}", 0.5 + 0.2 * i, y - 0.17, y, 2.7, 0.055, sides=16)
    face("dishwasher", 0, y - 0.15, 1.22, 0.74)
    box("Window frame", -1.5, 3.42, 3.6, 1.5, 3.5, 5.05)
    box("Window light L", -1.36, 3.38, 3.74, -0.07, 3.43, 4.92)
    box("Window light R", 0.07, 3.38, 3.74, 1.36, 3.43, 4.92)
    neck = [(1.9, 2.4 + 0.3 * math.cos(a), 4.15 + 0.3 * math.sin(a))
            for a in (math.radians(q) for q in range(0, 181, 15))]
    tube("Tap", [(1.9, 2.7, 3.18), (1.9, 2.7, 4.15), *neck, (1.9, 2.1, 3.85)], 0.05)
    box("Bowl", -2.5, 1.4, 3.18, -1.7, 2.2, 3.5, 0.1)


def sauna() -> None:
    """The model's own sauna, turned to face the viewer, against a piece of the patio wall."""
    parts = [o for o in bpy.data.objects if o.type == "MESH"]
    turn = Matrix.Rotation(-math.pi / 2, 4, "Z")
    for o in parts:
        if o.name not in bpy.context.scene.collection.objects:
            bpy.context.scene.collection.objects.link(o)
        if o.name.startswith("Glass"):
            o["pick"] = "sauna"
    bpy.context.view_layer.update()
    corners = [turn @ (o.matrix_world @ Vector(c)) for o in parts for c in o.bound_box]
    low = [min(p[i] for p in corners) for i in range(3)]
    high = [max(p[i] for p in corners) for i in range(3)]
    move = Matrix.Translation((-(low[0] + high[0]) / 2, FT - low[1], -low[2]))
    for o in parts:
        o.matrix_world = move @ turn @ o.matrix_world
    w, d, h = 10.2, 9.2, 8.6
    room_shell(w, d, h)
    rnd, z, count = random.Random(5), 0.0, 0
    while z < h - 0.35:  # uneven courses of ledge stone
        course = min(rnd.choice((0.32, 0.42, 0.52)), h - 0.3 - z)
        x = -w / 2
        while x < w / 2 - 0.01:
            end = min(w / 2, x + rnd.uniform(1.0, 2.4))
            end = w / 2 if w / 2 - end < 0.5 else end
            box(f"Stone {count}", x + 0.03, d - rnd.uniform(0.08, 0.2), z + 0.03, end - 0.03,
                d + 0.05, z + course - 0.03)
            x, count = end, count + 1
        z += course
    box("Coping", -w / 2 - 0.1, d - 0.35, h - 0.3, w / 2 + 0.1, d + 0.3, h)
    face("sauna", 0, 1.0, 3.95, 2.45)
    MARKS["roof"] = (0, 4.5, 7.9)


ROOMS = {"laundry": laundry, "kitchen": kitchen, "sauna": sauna}


# ── What is in the scene ───────────────────────────────────────────────


def stage_room(which: str) -> None:
    for o in list(bpy.data.objects):
        if which != "sauna" or not o.name.startswith(("Sauna", "Glass sauna")):
            bpy.data.objects.remove(o)
    MARKS.clear()
    ROOMS[which]()


def stage_house(job: dict) -> bpy.types.Object:
    """The house alone on a flat lawn, without `job["without"]`. Returns the lawn."""
    scene = bpy.context.scene
    site = next(c for c in scene.collection.children if base_name(c) == "Site")
    grounds = set(site.all_objects.keys())
    drop = FINE + tuple(job.get("without", ()))
    for o in list(bpy.data.objects):
        fine = any(word in o.name for word in drop)
        indoors = any(base_name(c) in NOT_HOUSE for c in o.users_collection)
        if o.type != "MESH" or o.name in grounds or fine or indoors:
            bpy.data.objects.remove(o)
        elif o.name.startswith("Glass") and o.get("area_id"):
            o["pick"] = o["area_id"]
    size, z = 600, GRADE * FT
    mesh = bpy.data.meshes.new("lawn")
    mesh.from_pydata([(-size, -size, z), (size, -size, z), (size, size, z), (-size, size, z)],
                     [], [(0, 1, 2, 3)])
    lawn = bpy.data.objects.new("lawn", mesh)
    scene.collection.objects.link(lawn)
    return lawn


def set_camera(job: dict):
    scene = bpy.context.scene
    direction = toward(*job["view"])
    camera = bpy.data.objects.new("Page camera", bpy.data.cameras.new("Page camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    data = camera.data
    data.type, data.ortho_scale = "ORTHO", job["width"] * FT
    data.clip_start, data.clip_end = 1, 600
    camera.location = Vector(job["at"]) * FT + direction * 150
    camera.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    w = job["size"][0]
    dx, dy = job.get("shift", (0, 0))
    data.shift_x, data.shift_y = -dx / w, dy / w
    bpy.context.view_layer.update()
    return camera


# ── Passes ─────────────────────────────────────────────────────────────


class Passes:
    """Renders flat passes of the current scene and turns them into masks."""

    def __init__(self, job: dict, out: str, lawn):
        self.job, self.out, self.lawn = job, out, lawn
        self.w, self.h = job["size"]
        self.objects = [o for o in bpy.data.objects if o.type == "MESH"]
        self.tmp = tempfile.mkdtemp()
        self.flats: dict = {}
        scene = bpy.context.scene
        render = scene.render
        render.resolution_x, render.resolution_y = self.w * SUPERSAMPLE, self.h * SUPERSAMPLE
        render.resolution_percentage, render.filter_size = 100, 0
        render.film_transparent = True
        render.image_settings.file_format = "OPEN_EXR"
        render.image_settings.color_depth = "32"
        scene.view_settings.view_transform = "Raw"
        scene.world = scene.world or bpy.data.worlds.new("dark")
        scene.world.use_nodes = True
        tree = scene.world.node_tree
        sky = next(n for n in tree.nodes if n.type == "BACKGROUND")
        for link in list(sky.inputs[0].links):
            tree.links.remove(link)
        sky.inputs[1].default_value = 0

    def _material(self, build):
        material = bpy.data.materials.new("pass")
        material.use_nodes = True
        tree = material.node_tree
        tree.nodes.clear()
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(build(tree), out.inputs[0])
        return material

    @staticmethod
    def _emit(tree, socket=None, value=0.0):
        emission = tree.nodes.new("ShaderNodeEmission")
        if socket is not None:
            tree.links.new(socket, emission.inputs[0])
        else:
            emission.inputs[0].default_value = (value, value, value, 1)
        return emission.outputs[0]

    def _flat(self, value: float):
        if value not in self.flats:
            self.flats[value] = self._material(lambda t: self._emit(t, value=value))
        return self.flats[value]

    def _wear(self, pick) -> None:
        for o in self.objects:
            o.data.materials.clear()
            o.data.materials.append(pick(o))
            for polygon in o.data.polygons:
                polygon.material_index = 0

    def _render(self, *, sunlit: bool = False) -> np.ndarray:
        scene = bpy.context.scene
        if sunlit:
            scene.render.engine = "CYCLES"
            cycles = scene.cycles
            cycles.samples, cycles.max_bounces, cycles.use_denoising = 1, 0, False
            cycles.pixel_filter_type, cycles.filter_width = "BOX", 0.01
        else:
            scene.render.engine = "BLENDER_EEVEE"
            scene.eevee.taa_render_samples = 1
        path = os.path.join(self.tmp, "pass.exr")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(path)
        image.colorspace_settings.name = "Non-Color"
        data = np.empty(len(image.pixels), np.float32)
        image.pixels.foreach_get(data)
        bpy.data.images.remove(image)
        rows, columns = self.h * SUPERSAMPLE, self.w * SUPERSAMPLE
        return data.reshape(rows, columns, 4)[::-1]

    def _shrink(self, mask: np.ndarray) -> np.ndarray:
        """A panel pixel is set when more than half of it is covered."""
        s = SUPERSAMPLE
        return mask.reshape(self.h, s, self.w, s).mean((1, 3)) > 0.5

    def save(self, tag: str, values: np.ndarray) -> None:
        """Write 0..255 values as an 8-bit grey PNG."""
        image = bpy.data.images.new("out", self.w, self.h)
        image.colorspace_settings.name = "Non-Color"
        rgba = np.ones((self.h, self.w, 4), np.float32)
        rgba[..., :3] = (values.astype(np.float32) / 255)[..., None]
        image.pixels.foreach_set(rgba[::-1].ravel())
        image.filepath_raw = os.path.join(self.out, f"{self.job['name']}-{tag}.png")
        image.file_format = "PNG"
        image.save()
        bpy.data.images.remove(image)

    def lines(self) -> None:
        """Outlines where the surface turns, jumps in depth or changes kind, plus the body."""
        def normals(tree):
            geometry = tree.nodes.new("ShaderNodeNewGeometry")
            shift = tree.nodes.new("ShaderNodeVectorMath")
            shift.operation = "MULTIPLY_ADD"
            shift.inputs[1].default_value = shift.inputs[2].default_value = (0.5, 0.5, 0.5)
            tree.links.new(geometry.outputs["Normal"], shift.inputs[0])
            return self._emit(tree, shift.outputs[0])

        def depth(tree):
            camera = tree.nodes.new("ShaderNodeCameraData")
            both = tree.nodes.new("ShaderNodeCombineColor")
            for channel, by in enumerate((FARTHEST, REPEAT)):
                part = tree.nodes.new("ShaderNodeMath")
                part.operation, part.inputs[1].default_value = "DIVIDE", by
                tree.links.new(camera.outputs["View Z Depth"], part.inputs[0])
                if channel:
                    whole, part = part, tree.nodes.new("ShaderNodeMath")
                    part.operation = "FRACT"
                    tree.links.new(whole.outputs[0], part.inputs[0])
                tree.links.new(part.outputs[0], both.inputs[channel])
            return self._emit(tree, both.outputs[0])

        def kind(o) -> float:
            if o == self.lawn:
                return 1.0
            if o.name.startswith("Glass"):
                return 0.8
            if o.name.startswith(("Frame", "Garage door", "Front door", "Door")) and self.lawn:
                return 0.55
            return 0.0

        shader = self._material(normals)
        self._wear(lambda o: shader)
        normal = self._render()[..., :3]
        shader = self._material(depth)
        self._wear(lambda o: shader)
        far = self._render()
        coarse, fine = far[..., 0] * FARTHEST, far[..., 1] * REPEAT
        z = np.rint((coarse - fine) / REPEAT) * REPEAT + fine
        z = np.where(far[..., 3] > 0.5, z / FT, 3000)
        self._wear(lambda o: self._flat(kind(o)))
        kinds = self._render()[..., 0]

        ink = np.zeros(z.shape, bool)
        for axis in (0, 1):
            step = lambda v: np.roll(v, -1, axis)  # noqa: E731
            turn = np.abs(normal - step(normal)).sum(-1) > 0.25
            bend = np.abs(2 * z - step(z) - np.roll(z, 1, axis)) > 0.25
            jump = (np.abs(z - step(z)) > 0.5) & bend
            ink |= turn | jump | (np.abs(kinds - step(kinds)) > 0.1)
        ink &= _crowded(ink)  # specks where walls meet flush
        ink[:3] = ink[-3:] = False
        ink[:, :3] = ink[:, -3:] = False
        r = self.job["line"]
        thick = ink.copy()
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    thick |= np.roll(ink, (dy, dx), (0, 1))
        self.save("lines", self._shrink(thick) * 255)
        body = far[..., 3] > 0.5 if self.lawn is None else (kinds < 0.95) & (far[..., 3] > 0.5)
        self.save("body", self._shrink(body) * 255)

    def picks(self) -> list[str]:
        """An index image of the glass: 0 is none, then 1 for each name returned."""
        names = sorted({o["pick"] for o in self.objects if o.get("pick")})
        value = {name: (i + 1) / 64 for i, name in enumerate(names)}
        self._wear(lambda o: self._flat(value.get(o.get("pick"), 0.0)))
        index = np.rint(self._render()[..., 0] * 64).astype(int)
        index[index > len(names)] = 0
        out = np.zeros((self.h, self.w), np.uint8)
        for i in range(len(names)):
            out[self._shrink(index == i + 1)] = i + 1
        self.save("picks", out)
        return names

    def shade(self, suns: dict[str, tuple[float, float]]) -> None:
        """What the sun doesn't reach, on the house and the lawn, for each named sun."""
        white = self._material(lambda t: t.nodes.new("ShaderNodeBsdfDiffuse").outputs[0])
        self._wear(lambda o: white)
        lamp = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
        lamp.data.energy, lamp.data.angle = 10, 0
        bpy.context.scene.collection.objects.link(lamp)
        for tag, sun in suns.items():
            lamp.rotation_euler = toward(*sun).to_track_quat("Z", "Y").to_euler()
            seen = self._render(sunlit=True)
            self.save(tag, self._shrink((seen[..., 0] < 0.06) & (seen[..., 3] > 0.5)) * 255)


def _crowded(ink: np.ndarray, reach: int = 13, least: int = 9) -> np.ndarray:
    """True where a `reach`-wide window holds at least `least` ink samples."""
    half = reach // 2
    total = np.pad(ink.astype(np.int32), ((half + 1, half), (half + 1, half))).cumsum(0).cumsum(1)
    count = total[reach:, reach:] - total[:-reach, reach:] - total[reach:, :-reach]
    count = count + total[:-reach, :-reach]
    return count[:ink.shape[0], :ink.shape[1]] >= least


# ── Jobs ───────────────────────────────────────────────────────────────


def room_corners(area: str) -> dict[str, tuple[float, float, float]]:
    """The corners of a real room, from its floor to a little under the next one."""
    low, high = bounds(f"Floor {area}")
    corners = {}
    for a, x in enumerate((low.x, high.x)):
        for b, y in enumerate((low.y, high.y)):
            for c, z in enumerate((low.z + 0.1, low.z + 8.1)):
                corners[f"{a}{b}{c}"] = (x, y, z)
    return corners


def run(job: dict, out: str) -> None:
    bpy.ops.wm.open_mainfile(filepath=MODEL)
    points: dict[str, tuple[float, float, float]] = {}
    if "gap" in job:
        points.update(room_corners(job["gap"]))
    if "axes" in job:
        points.update({"0": (0, 0, 0), "x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)})
        ridge_low, ridge_high = bounds("Main roof front 0")
        chimney_low, chimney_high = bounds("Chimney")
        pointers = {
            "roof": (ridge_low.x, ridge_high.y, ridge_high.z),
            "chimney": ((chimney_low.x + chimney_high.x) / 2, (chimney_low.y + chimney_high.y) / 2,
                        bounds("Chimney cap")[1].z)}
    lawn = None
    if "room" in job:
        stage_room(job["room"])
        points.update(MARKS)
    else:
        lawn = stage_house(job)
    camera = set_camera(job)
    passes = Passes(job, out, lawn)
    facts: dict = {}
    if job.get("lines", True):
        passes.lines()
    if job.get("picks"):
        facts["picks"] = passes.picks()
    if job.get("suns"):
        passes.shade(job["suns"])
    where = {}
    for name, p in points.items():
        seen = world_to_camera_view(bpy.context.scene, camera, Vector(p) * FT)
        where[name] = [seen.x * passes.w, (1 - seen.y) * passes.h]
    facts["points"] = where
    if "axes" in job:
        facts["pointers"] = pointers
        facts["ground"] = GRADE
    with open(os.path.join(out, f"{job['name']}.json"), "w") as f:
        json.dump(facts, f)
    print("drew", job["name"], flush=True)


MODEL = bpy.data.filepath
if __name__ == "__main__":
    out_dir, jobs_path = sys.argv[sys.argv.index("--") + 1:][:2]
    with open(jobs_path) as f:
        for item in json.load(f):
            run(item, out_dir)
