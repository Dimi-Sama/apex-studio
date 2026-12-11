# SPDX-License-Identifier: GPL-3.0-or-later
"""Installed FH6 car archive -> VehicleAsset (numpy, no bpy).

Reads only unencrypted car/library archives. The game database (which holds
tyre sizes) is encrypted and is never touched, so wheel sizes are estimated
from the car's own geometry and can be adjusted after import.
"""
import re
import struct
import time
import zipfile
from pathlib import Path

import numpy as np

from ...core.vehicle import MaterialSpec, MeshData, MovablePart, VehicleAsset, WheelDef
from .. import common
from . import archive, carbin, interior, modelbin
from . import material as fhmat
from .bundle import FormatError

WHEEL_CODE = {"LF": "FL", "RF": "FR", "LR": "RL", "RR": "RR"}
# ForzaTech (left-handed, Y up, +Z forward) -> vehicle space; mirrors, so winding flips
AXES = np.array([[-1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)  # row vectors

MAKES = {
    "ACU": "Acura", "ALF": "Alfa Romeo", "AST": "Aston Martin", "AUD": "Audi", "BEN": "Bentley",
    "BMW": "BMW", "BUG": "Bugatti", "BUI": "Buick", "CAD": "Cadillac", "CHE": "Chevrolet",
    "DAT": "Datsun", "DOD": "Dodge", "FER": "Ferrari", "FIA": "Fiat", "FOR": "Ford",
    "GMC": "GMC", "HON": "Honda", "HUM": "Hummer", "HYU": "Hyundai", "INF": "Infiniti",
    "JAG": "Jaguar", "JEE": "Jeep", "KIA": "Kia", "KOE": "Koenigsegg", "KTM": "KTM",
    "LAM": "Lamborghini", "LAN": "Lancia", "LEX": "Lexus", "LOT": "Lotus", "MAS": "Maserati",
    "MAZ": "Mazda", "MCL": "McLaren", "MER": "Mercedes-Benz", "MIN": "MINI", "MIT": "Mitsubishi",
    "NIS": "Nissan", "PAG": "Pagani", "PEU": "Peugeot", "PON": "Pontiac", "POR": "Porsche",
    "REN": "Renault", "RIM": "Rimac", "SHE": "Shelby", "SUB": "Subaru", "SUZ": "Suzuki",
    "TOY": "Toyota", "VOL": "Volvo", "VW": "Volkswagen",
}


def parse_car_id(car_id):
    """'ACU_Integra_23' -> (manufacturer, model, year)."""
    m = re.match(r"^([A-Za-z0-9]+)_(.+)_(\d{2})$", car_id)
    if not m:
        return car_id.split("_")[0], car_id, 0
    code, model, yy = m.groups()
    year = int(yy) + (2000 if int(yy) <= 27 else 1900)
    return MAKES.get(code.upper(), code.upper()), model.replace("_", " "), year


def _convert(points):
    return points @ AXES


def _factory_paints(data):
    """ManufacturerColors.bin: [(name, linear rgb)] in factory order."""
    out = []
    if not data:
        return out
    for m in re.finditer(rb"Game:[^\x00-\x1f]{10,200}?\.materialbin", data):
        tail = data[m.end():m.end() + 13]
        if len(tail) == 13 and tail[0] == 1:
            rgb = struct.unpack("<3f", tail[1:])
            if all(0.0 <= c <= 4.0 for c in rgb):
                name = m.group().decode("latin-1").split("\\")[-1].rsplit(".", 1)[0]
                if all(name != n for n, _ in out):
                    out.append((name, tuple(float(c) for c in rgb)))
    return out


# --------------------------------------------------------------------- materials
_PARENT_RULES = [
    ("blur", r"wheelblur"), ("paint", r"carpaint"), ("rim", r"wheelpaint"), ("glass", r"glass(?!_limo)|defrost"),
    ("glass_tint", r"limotint"), ("carbon", r"carbonfiber"), ("leather", r"leather|stitch"),
    ("fabric", r"nylon|cloth|alcantara|felt|carpet"), ("rubber", r"rubber|tire|tyre"),
    ("chrome", r"chrome"), ("disc", r"brakerotor|rotoredge"), ("black", r"blackhole|blackframe"),
    ("display", r"digitalscreen"), ("mirror", r"mirror"), ("lens", r"reflector"),
    ("emissive", r"emitter"), ("livery", r"label|badge|plate"),
    ("metal", r"metal|steel|alum|titanium|anodi|screw"), ("plastic", r"plastic|detail|grille|radiator"),
]
_FX_TEXTURES = re.compile(r"dmg_|mudfx|snowfx|rainstreak|tilingnoise|anisoflakes|orangepeel|"
                          r"flatcolor_mask|maskonechn|surfacefx|scratch|scrape|splatter", re.I)
_PLACEHOLDER = re.compile(r"defaultshader|debug_|noise_mask|paintlivery|ch1_normao", re.I)
_SLOT_PARAMS = {"base_tex": "0x85E937A9", "rmao_tex": "0x8D9C56EF", "normal_tex": "0xF9E8078D"}
_SLOT_NAMES = {
    "base_tex": r"_basecolou?r|_diff|_albedo",
    "rmao_tex": r"_rmao",
    "normal_tex": r"_normal|_nrml",
    "alpha_tex": r"_alpha_|_opac",
    "emissive_tex": r"_emissive|_emis_",
}


def _category(slot_name, mat):
    parent = (mat.parent or "").replace("\\", "/").lower().split("/")[-1]
    shader = " ".join(mat.chain).lower()
    for category, pattern in _PARENT_RULES:
        if re.search(pattern, parent):
            return category
    if "car_carpaint" in shader or "automotive_paint" in shader:
        return "paint"
    return common.category_from_name(slot_name)


def _texture_slots(mat):
    slots = {}
    for slot, key in _SLOT_PARAMS.items():
        path = mat.textures.get(key)
        if path and not _FX_TEXTURES.search(path) and not _PLACEHOLDER.search(path):
            slots[slot] = path
    for _, path in mat.textures.items():
        leaf = path.replace("\\", "/").lower().split("/")[-1]
        if _FX_TEXTURES.search(leaf) or _PLACEHOLDER.search(leaf):
            continue
        for slot, pattern in _SLOT_NAMES.items():
            if slot not in slots and re.search(pattern, leaf):
                slots[slot] = path
    return slots


def _param(mat, *names, default=None):
    for n in names:
        v = mat.params.get(n)
        if v is not None:
            return v
    return default


def _build_spec(key, slot_name, mat, category, group, load_texture, paint):
    spec = MaterialSpec(key, category=category, source=f"{slot_name} <{mat.parent.split(chr(92))[-1]}>")
    base = {"chrome": (0.85, 0.85, 0.86), "metal": (0.45, 0.45, 0.46), "rubber": (0.02,) * 3,
            "tyre": (0.015,) * 3, "disc": (0.25,) * 3, "black": (0.004,) * 3,
            "leather": (0.03,) * 3, "plastic": (0.03,) * 3, "carbon": (0.012,) * 3}.get(category, (0.35,) * 3)
    spec.roughness = {"chrome": 0.06, "metal": 0.35, "rubber": 0.8, "tyre": 0.85, "plastic": 0.45,
                      "leather": 0.55, "fabric": 0.9, "paint": 0.35, "rim": 0.3, "glass": 0.02,
                      "lens": 0.1, "disc": 0.4, "carbon": 0.25, "mirror": 0.02}.get(category, 0.5)
    spec.metallic = {"chrome": 1.0, "metal": 0.9, "disc": 1.0, "rim": 0.85, "paint": 0.35,
                     "mirror": 1.0}.get(category, 0.0)
    tint = _param(mat, "BaseColor_Tint", "BaseColor")
    if isinstance(tint, tuple):
        base = tuple(float(c) for c in tint[:3])
        spec.tint_base = True
    spec.base_color = base
    spec.roughness_shift = float(_param(mat, "Roughness_Shift", default=0.0))

    slots = _texture_slots(mat)
    if category in ("paint", "rim", "glass", "glass_tint"):
        slots.pop("base_tex", None)
        slots.pop("rmao_tex", None)
    for attr, path in slots.items():
        name = load_texture(path)
        if name:
            setattr(spec, attr, name)
    if spec.rmao_tex:
        spec.uncertain.append("RMAO read as R=roughness, G=metallic, B=occlusion")

    if category in ("paint", "rim"):
        colour = _param(mat, "PaintColorColorParam")
        if category == "paint" and paint is not None:
            spec.base_color = paint
        elif isinstance(colour, tuple):
            spec.base_color = tuple(float(c) for c in colour[:3])
        spec.coat = 1.0
        spec.tint_base = False
    if category == "carbon":
        spec.coat = 0.8
    if category in ("glass", "glass_tint"):
        colour = _param(mat, "GlassColor", "GlassColor0ColorParam")
        spec.base_color = tuple(float(c) for c in colour[:3]) if isinstance(colour, tuple) else (0.8, 0.85, 0.85)
        spec.alpha = 0.55 if category == "glass_tint" else 0.22
        spec.tint_base = False
    if category == "lens" and "reflector" not in (mat.parent or "").lower():
        colour = _param(mat, "GlassColor", "GlassColor0ColorParam")
        rgb = tuple(float(c) for c in colour[:3]) if isinstance(colour, tuple) else (0.85, 0.85, 0.85)
        coloured = max(rgb) - min(rgb) > 0.15
        spec.base_color = rgb if coloured else (0.85, 0.85, 0.85)
        spec.alpha = 0.65 if coloured else 0.18
        spec.tint_base, spec.roughness = False, 0.03
        spec.base_tex = spec.rmao_tex = ""
    if category == "livery" or _param(mat, "AlphaTransparency"):
        if spec.alpha_tex:
            spec.alpha_clip = True
        elif spec.base_tex:
            spec.alpha_from_base, spec.alpha_clip = True, True

    u, v = _param(mat, "U_Tiling", default=1.0), _param(mat, "V_Tiling", default=1.0)
    spec.uv_scale = (float(u) or 1.0, float(v) or 1.0)
    spec.uv_map = "TEXCOORD0" if _param(mat, "UVChoice_OnCh1_OffCh2", default=True) else "TEXCOORD1"

    if group:
        spec.light_group = group
        names = {"head": "Headlight_Color", "high": "Headlight_Color", "tail": "Taillight_Color",
                 "brake": "Brakelight_Color", "reverse": "Reverselight_Color",
                 "indicator_l": "MarkerLight_Color", "indicator_r": "MarkerLight_Color",
                 "drl": "DTRL_Color", "fog": "Headlight_Color"}
        fallback = (1.0, 0.02, 0.01) if group in ("tail", "brake") else (1.0, 0.95, 0.85)
        if group.startswith("indicator"):
            fallback = (1.0, 0.4, 0.0)
        colour = _param(mat, names.get(group, ""), default=fallback)
        spec.emissive = tuple(float(c) for c in colour[:3])
    return spec


# ---------------------------------------------------------------------- importer
class _Loader:
    def __init__(self, media, car_id, lod, paint_index):
        self.media = Path(media)
        self.car_id = car_id
        zpath = self.media / "Cars" / f"{car_id}.zip"
        if not zpath.is_file():
            raise FormatError(f"{car_id}: car archive not found")
        self.files = archive.GameFiles(media)
        self.lod_mask = 1 << (lod + 1)
        self.asset = None
        self.materials_cache = {}
        self.textures_by_path = {}
        self.paint = None
        self.paint_index = paint_index

    def car_path(self, leaf):
        return f"game:\\media\\cars\\{self.car_id}\\{leaf}"

    def read(self, path):
        try:
            return self.files.read(path)
        except archive.ArchiveError as exc:
            self.asset.diagnostics.warn(str(exc))
            return None

    def texture(self, path):
        key = path.lower()
        if key in self.textures_by_path:
            return self.textures_by_path[key]
        name = ""
        data = self.read(path)
        if data is None:
            self.asset.diagnostics.missing.append(f"texture {path}")
        else:
            try:
                tex = fhmat.parse_swatchbin(data)
                name = path.replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
                if name in self.asset.textures:
                    name += f"_{len(self.asset.textures)}"
                self.asset.textures[name] = (".dds", tex.to_dds(self.max_texture))
            except FormatError as exc:
                self.asset.diagnostics.warn(f"texture {path.split(chr(92))[-1]}: {exc}")
        self.textures_by_path[key] = name
        return name

    def material(self, slot, role, centre, source_name):
        try:
            raw = bytes(slot.data)
            mat = self.materials_cache.get(raw)
            if mat is None:
                mat = fhmat.parse_material(raw, self.read, slot.name)
                self.materials_cache[raw] = mat
        except FormatError as exc:
            self.asset.diagnostics.warn(f"material {slot.name}: {exc}")
            mat = fhmat.Material(slot.name)
        base_name = slot.name.split("|")[0]
        category = _category(base_name, mat)
        if role == "tyre":
            category = "tyre"
        group = ""
        lamp = re.search(r"headlight|taillight|foglight|primarylights|secondarylights|platelight",
                         source_name, re.I)
        if lamp and category in ("emissive", "lens", "chrome", "plastic", "glass", "metal"):
            is_emitter = "emitter" in (mat.parent or "").lower() or category == "emissive"
            if is_emitter:
                group = common.light_group(f"{source_name} {base_name}", centre)
                category = "emissive"
            elif category == "glass":
                category = "lens"
        elif category == "emissive":
            category = "plastic"
        if lamp and category == "lens" and not group:
            # coloured lamp lenses are what visibly lights up at the rear
            colour = _param(mat, "GlassColor", "GlassColor0ColorParam")
            if isinstance(colour, tuple):
                r, g, b = (float(c) for c in colour[:3])
                if r > 0.15 and b < r * 0.3:
                    if g < r * 0.12:
                        group = "tail" if centre[1] > 0 else ""
                    elif g < r * 0.7:
                        group = "indicator_l" if centre[0] > 0 else "indicator_r"
        key = f"{base_name}"
        if group:
            key += f"@{group}"
        existing = self.asset.materials.get(key)
        signature = (mat.parent, tuple(sorted(mat.textures.items())), repr(_param(mat, "BaseColor_Tint")))
        n = 1
        while existing is not None and existing._signature != signature:
            n += 1
            key = f"{base_name}.{n}" + (f"@{group}" if group else "")
            existing = self.asset.materials.get(key)
        if existing is None:
            spec = _build_spec(key, base_name, mat, category, group, self.texture, self.paint)
            spec._signature = signature
            self.asset.materials[key] = spec
        return key, self.asset.materials[key].category

    def model(self, path):
        data = self.read(path)
        if data is None:
            self.asset.diagnostics.missing.append(f"model {path}")
            return None
        try:
            model = modelbin.parse(data, lod_mask=self.lod_mask)
            if not model.meshes and model.materials:
                # Only take a finer level. A part that exists solely at coarser
                # levels is a distance proxy the game does not draw up close.
                fallback = _finer_lod(modelbin.parse(data, lod_mask=0x7F), self.lod_mask)
                if fallback:
                    model = modelbin.parse(data, lod_mask=fallback)
        except FormatError as exc:
            self.asset.diagnostics.unsupported.append(f"{path.split(chr(92))[-1]}: {exc}")
            return None
        for w in model.warnings:
            self.asset.diagnostics.warn(f"{path.split(chr(92))[-1]}: {w}")
        return model


def _finer_lod(model, wanted):
    """Mask of the coarsest level finer than `wanted` that has meshes, else 0."""
    present = 0
    for mesh in model.meshes:
        present |= mesh.lod_flags
    for bit in range(wanted.bit_length() - 2, -1, -1):
        if present & (1 << bit):
            return 1 << bit
    return 0


def _classify(path, bone_name, part, mesh_name=""):
    """(role, wheel_key, movable_key)."""
    leaf = path.replace("\\", "/").lower().split("/")[-1]
    folder = path.replace("\\", "/").lower()
    suffix = (bone_name or "")[-2:]
    if part == "Brakes":
        wheel = WHEEL_CODE.get(suffix, "")
        if "caliper" in leaf:
            return "caliper", wheel, ""
        return "disc", wheel, ""
    if "controlarm" in leaf:
        return "suspension", WHEEL_CODE.get(suffix, ""), ""
    # some cars keep the wheel's meshes inside the column's file
    if "steeringwheel" in leaf or ("steeringcolumn" in leaf and "steeringwheel" in mesh_name.lower()):
        return "steering_wheel", "", "steering_wheel"
    mesh_bone = bone_name or ""
    m = re.match(r"boneDoor(LF|RF|LR|RR)$", mesh_bone)
    door = m.group(1) if m else ""
    if not door:
        m = re.search(r"^(?:door(?!jamb|sill)[a-z]*?|speakerdoor|glass)(lf|rf|lr|rr)(?:int)?_", leaf)
        door = m.group(1).upper() if m else ""
        m = re.search(r"^wingmirror(l|r)_", leaf)
        if m:
            door = m.group(1).upper() + "F"
    if door:
        key = {"LF": "door_L", "RF": "door_R", "LR": "door_RL", "RR": "door_RR"}[door]
        return "door", "", key
    if mesh_bone == "boneHood" or re.match(r"hood(liner)?_", leaf):
        return "hood", "", "hood"
    if mesh_bone == "boneTrunk" or re.match(r"(trunk(badge|liner|emblem)?|wing|trunkemblem)_", leaf):
        return "trunk", "", "trunk"
    if "/interior" in folder:
        return "interior", "", ""
    if re.search(r"/windows/|^glass", folder) or leaf.startswith("glass"):
        return "glass", "", ""
    if "lights/" in folder:
        return "light", "", ""
    if leaf.startswith("exhaust"):
        return "exhaust", "", ""
    if "wiper" in leaf:
        return "wiper", "", ""
    return "body", "", ""


def _add_model(loader, model, matrix, name, part, role=None, wheel="", weights=None, scale_x=1.0,
               attach_bone=""):
    """Append every mesh of `model`, placed by the carbin `matrix` (row vectors)."""
    asset = loader.asset
    for sub in model.meshes:
        local = sub.morphed(weights) if weights is not None else sub.positions
        local = local * np.array([scale_x, 1.0, 1.0])
        bone = model.bones[sub.bone] if 0 <= sub.bone < len(model.bones) else None
        transform = (bone.matrix if bone is not None else np.eye(4)) @ matrix
        positions = _convert(local @ transform[:3, :3] + transform[3, :3])
        normals = None
        if sub.normals is not None:
            normals = sub.normals / np.array([scale_x, 1.0, 1.0])
            normals = _convert(normals @ transform[:3, :3])
            length = np.linalg.norm(normals, axis=1, keepdims=True)
            normals = normals / np.where(length > 1e-8, length, 1)
        triangles = sub.triangles
        if np.linalg.det(transform[:3, :3]) > 0:  # AXES mirrors, a mirrored carbin transform cancels it
            triangles = triangles[:, [0, 2, 1]]

        # the carbin attachment wins: mirrored instances reuse left-side parts
        bone_name = attach_bone if attach_bone.startswith("bone") else (bone.name if bone is not None else "")
        mrole, mwheel, movable = _classify(name, bone_name, part, sub.name)
        mrole, mwheel = role or mrole, wheel or mwheel
        slot = model.materials.get(sub.material)
        centre = positions.mean(0)
        if mrole == "door":  # side comes from where the instance actually sits
            rear = movable in ("door_RL", "door_RR")
            movable = ("door_RL" if rear else "door_L") if centre[0] > 0 else ("door_RR" if rear else "door_R")
        if slot is None:
            key, category = "APX_missing", "generic"
            asset.materials.setdefault(key, MaterialSpec(key))
        else:
            key, category = loader.material(slot, mrole, centre, name)
        if category == "black" and "backfac" in (slot.name if slot else "").lower():
            continue
        if category == "blur":  # spinning-wheel stand-ins, only meant for motion
            continue
        if mrole == "body" and category in ("glass", "glass_tint"):
            mrole = "glass"
        uvs = [(f"TEXCOORD{i}", uv) for i, uv in enumerate(sub.uvs) if uv is not None and i < 3]
        leaf = name.replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
        asset.meshes.append(MeshData(f"{leaf}.{sub.name}", positions, triangles, key,
                                     normals=normals, uvs=uvs, role=mrole, wheel=mwheel,
                                     movable=movable, node_path=name, bone=bone_name))


def _arch_radius(meshes, hub):
    """Smallest wheel-arch distance above an axle, from body panels."""
    points = [m.positions for m in meshes
              if m.role in ("body", "door") and re.search(r"fender|bumper|body|quarter|skirt|door", m.node_path, re.I)]
    if not points:
        return 0.0
    v = np.vstack(points)
    outer = abs(hub[0])
    d = v - hub
    sel = ((np.sign(v[:, 0]) == np.sign(hub[0])) & (np.abs(v[:, 0]) > outer - 0.17)
           & (np.abs(v[:, 0]) < outer + 0.15) & (d[:, 2] > 0) & (np.abs(d[:, 1]) < d[:, 2]))
    r = np.hypot(d[sel, 1], d[sel, 2])
    r = r[r > 0.22]
    return float(np.percentile(r, 1)) if len(r) > 20 else 0.0


def estimate_sizes(arches, floor_depth, year):
    """Tyre radius/width and rim diameter (inches).

    `arches`: wheel-arch distances per wheel; `floor_depth`: axle height above the
    lowest body panel. Each gives a radius cue (arch minus gap, depth plus
    ground clearance); they are averaged because each fails on different cars.
    """
    cues = []
    valid = [a for a in arches if 0.27 < a < 0.75]
    if valid:
        cues.append(min(valid) - 0.04)
    if floor_depth and 0.08 < floor_depth < 0.32:
        cues.append(floor_depth + 0.12)
    if cues:
        radius = float(np.clip(np.mean(cues), 0.29, 0.40))
        confidence = 0.55 if len(cues) == 2 and abs(cues[0] - cues[1]) < 0.05 else 0.4
    else:
        radius, confidence = 0.32, 0.25
    era = 2 if year >= 2005 else 1 if year >= 1990 else 0
    ratio = (0.62, 0.66, 0.70)[era]
    rim_in = int(np.clip(round(2 * radius * ratio / 0.0254), 13, 22))
    width = float(np.clip(radius * (0.58, 0.66, 0.73)[era], 0.165, 0.34))
    return radius, width, rim_in, confidence


def load(media, car_id, lod=0, paint=0, tyre="", wheel_override=None, max_texture=2048):
    """Import one car. `wheel_override` = {"F"/"R": (radius_m, width_m, rim_inches)}."""
    started = time.perf_counter()
    loader = _Loader(media, car_id, lod, paint)
    loader.max_texture = max_texture
    make, model_name, year = parse_car_id(car_id)
    asset = VehicleAsset("FH6", car_id, f"{make} {model_name} ({year})" if year else car_id,
                         make, model_name, year)
    loader.asset = asset
    asset.lod = f"LOD{lod}"
    diag = asset.diagnostics
    try:
        _load(loader, tyre, wheel_override or {})
    except zipfile.BadZipFile as exc:
        raise FormatError(f"{car_id}: archive unreadable ({exc})") from exc
    finally:
        for reason in loader.files.unreadable.values():
            diag.warn(reason)
        loader.files.close()
    diag.imported.append(f"{len(asset.meshes)} meshes, {len(asset.materials)} materials, "
                         f"{len(asset.textures)} textures")
    diag.duration = time.perf_counter() - started
    return asset


def _load(loader, tyre, override):
    asset, car_id = loader.asset, loader.car_id
    diag = asset.diagnostics
    scene_data = loader.read(loader.car_path(f"{car_id}.carbin"))
    if scene_data is None:
        raise FormatError(f"{car_id}: no carbin scene in the archive")
    scene = carbin.parse(scene_data)
    diag.info.update({"Carbin version": scene.version, "Car ordinal": scene.ordinal})

    asset.paint_options = _factory_paints(loader.read(loader.car_path("ManufacturerColors.bin")))
    if asset.paint_options:
        name, rgb = asset.paint_options[min(loader.paint_index, len(asset.paint_options) - 1)]
        loader.paint, asset.skin = rgb, name

    skeleton_leaf = scene.skeleton.split("\\", 4)[-1]
    skeleton = loader.model(loader.car_path(skeleton_leaf))
    bones = {b.name: _convert(b.matrix[3, :3]) for b in skeleton.bones} if skeleton else {}

    wheel_models = {}
    for entry in scene.stock_models():
        leaf = entry.path.replace("\\", "/").lower()
        if "__slod" in leaf or "proxylod" in leaf or not entry.draw_groups & 0x0B:
            continue
        suffix = entry.bone[-2:]
        if entry.part == "WheelStyle":
            wheel_models[WHEEL_CODE.get(suffix, suffix)] = entry
            continue
        model = loader.model(entry.path)
        if model is None:
            continue
        _add_model(loader, model, entry.matrix, entry.path, entry.part, attach_bone=entry.bone)

    # ---- wheels: size from the arches, placement from the carbin track-outer transforms
    hubs = {k: _convert(e.matrix[3, :3]) for k, e in wheel_models.items()}
    sizes = {}
    for axle in ("F", "R"):
        keys = [k for k in hubs if k.startswith(axle)]
        if not keys:
            continue
        probes = []
        for k in keys:
            inboard = hubs[k].copy()
            inboard[0] -= np.sign(inboard[0]) * 0.12
            probes.append(_arch_radius(asset.meshes, inboard))
        sizes[axle] = probes
    arches = [a for p in sizes.values() for a in p]
    floor = [np.percentile(m.positions[:, 2], 1) for m in asset.meshes
             if m.role in ("body", "door") and len(m.positions) > 200]
    depth = float(np.mean([h[2] for h in hubs.values()]) - np.percentile(floor, 3)) if floor and hubs else 0.0
    diag.info["Sizing cues"] = f"arches {[round(a, 3) for a in arches]}, floor depth {depth:.3f}"
    radius, width, rim_in, confidence = estimate_sizes(arches, depth, asset.year)
    # a real (non-placeholder) skeleton places the hub bone half a tyre width inboard
    measured = []
    for k, hub in hubs.items():
        bone = bones.get("spindle" + {v: c for c, v in WHEEL_CODE.items()}.get(k, k))
        if bone is not None and k.startswith("F") and np.linalg.norm(bone[1:] - hub[1:]) < 0.015:
            w = 2 * (abs(hub[0]) - abs(bone[0]))
            if 0.15 < w < 0.36:
                measured.append(w)
    if measured:
        width = float(np.mean(measured))
    outer = {a: np.mean([abs(hubs[k][0]) for k in hubs if k.startswith(a)])
             for a in "FR" if any(k.startswith(a) for k in hubs)}
    per_axle = {"F": (radius, width, rim_in), "R": (radius, width, rim_in)}
    if "F" in outer and "R" in outer:
        extra = float(np.clip(2 * (outer["R"] - outer["F"]), -0.01, 0.06))
        per_axle["R"] = (radius, width + max(extra, 0.0), rim_in)
    per_axle.update(override)
    diag.info["Estimated tyres"] = ", ".join(
        f"{a}: {w * 1000:.0f} mm wide, {r * 2:.3f} m dia, {d}\" rim" for a, (r, w, d) in per_axle.items())

    tyre_name = tyre or ("tire_vintage" if 0 < asset.year < 1975 else "tire_c")
    tyre_path = f"game:\\media\\cars\\_library\\scene\\tires\\{tyre_name}\\"
    tyre_leaf = tyre_name.replace("tire_", "tireL_", 1) + ".modelbin"
    tyre_model = loader.model(tyre_path + tyre_leaf)

    centres = {}
    for key, entry in wheel_models.items():
        r, w, d = per_axle[key[0]]
        hub = hubs[key]
        side = np.sign(hub[0]) or 1.0
        centre = np.array([hub[0] - side * w / 2, hub[1], hub[2]])
        centres[key] = (centre, r, w, d)
        rim_model = loader.model(entry.path)
        if rim_model is not None:
            weights = ((d - 10) / 14, (1 - w) / 0.9)
            _add_model(loader, rim_model, entry.matrix, entry.path, "WheelStyle", "rim", key, weights)
        if tyre_model is not None:
            weights = ((r * 1000 - 225) / 275, (d - 10) / 14, 0.0, 0.0, 0.0)
            _add_model(loader, tyre_model, entry.matrix, tyre_path + tyre_leaf, "TireCompound",
                       "tyre", key, weights, scale_x=w)

    if not asset.meshes:
        raise FormatError(f"{car_id}: no renderable geometry found")
    # two-door cars: rear quarter windows share the LR/RR bones but are not doors
    if not any(re.search(r"[\\/]door[a-z]*(lr|rr)_", m.node_path, re.I) for m in asset.meshes):
        for m in asset.meshes:
            if m.movable in ("door_RL", "door_RR"):
                m.movable, m.role = "", "glass"

    # ground the car: lowest tyre point at Z = 0
    tyre_points = [m.positions[:, 2].min() for m in asset.meshes if m.role == "tyre"]
    lift = -min(tyre_points) if tyre_points else -min(m.positions[:, 2].min() for m in asset.meshes)
    shift = np.array([0.0, 0.0, lift])
    for m in asset.meshes:
        m.positions = m.positions + shift

    for key, (centre, r, w, d) in centres.items():
        c = centre + shift
        tyres = [m.positions for m in asset.meshes if m.wheel == key and m.role == "tyre"]
        if tyres:
            p = np.vstack(tyres)
            r = float(np.percentile(np.hypot(p[:, 1] - c[1], p[:, 2] - c[2]), 99.8))
        asset.wheels[key] = WheelDef(key, tuple(map(float, c)), float(r), float(w), d * 0.0127,
                                     confidence, "carbin position; size estimated from wheel arches")
    for key in ("FL", "FR", "RL", "RR"):
        if key not in asset.wheels:
            diag.warn(f"wheel {key} not found in the scene")
    diag.warn("tyre size and rim diameter are estimates; adjust them with 'Wheel Size' if needed")

    # ---- movable parts, pivots from the skeleton
    door_bones = {"door_L": "boneDoorLF", "door_R": "boneDoorRF", "door_RL": "boneDoorLR",
                  "door_RR": "boneDoorRR", "hood": "boneHood", "trunk": "boneTrunk",
                  "steering_wheel": "boneSteeringWheelSpindle"}
    for key in sorted({m.movable for m in asset.meshes if m.movable}):
        points = np.vstack([m.positions for m in asset.meshes if m.movable == key])
        kind = key.split("_")[0]
        bone = bones.get(door_bones.get(key, ""))
        if key == "steering_wheel":
            _, _, vt = np.linalg.svd(points - points.mean(0), full_matrices=False)
            axis = vt[2] if vt[2][1] > 0 else -vt[2]
            pivot = (points.min(0) + points.max(0)) / 2
            asset.movables[key] = MovablePart(key, tuple(map(float, pivot)), tuple(map(float, axis)),
                                              0.0, 0.9, "rim bounding box + plane fit")
            continue
        pivot, axis, angle = common.hinge_for(kind, points)
        confidence_part, source = 0.6, "bounding-box hinge estimate"
        if bone is not None:
            pivot = tuple(map(float, bone + shift))
            confidence_part, source = 0.95, "game skeleton bone"
        asset.movables[key] = MovablePart(key, pivot, axis, angle, confidence_part, source)

    asset.exhaust_locations = [tuple(map(float, p + shift)) for n, p in bones.items()
                               if n.startswith("boneExhaust")]
    if not asset.exhaust_locations:
        diag.warn("no exhaust bones; a default emitter is placed at the rear")
    interior.apply(asset, bones, shift, interior.read_metadata(loader.media, car_id))
