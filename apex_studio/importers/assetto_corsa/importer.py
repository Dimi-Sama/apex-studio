# SPDX-License-Identifier: GPL-3.0-or-later
"""Assetto Corsa vehicle folder -> VehicleAsset (no bpy)."""
import re
import time
from pathlib import Path

import numpy as np

from ...core.vehicle import MaterialSpec, MeshData, MovablePart, VehicleAsset, WheelDef
from .. import common
from . import ac_data, interior, kn5

WHEEL_CODE = {"LF": "FL", "RF": "FR", "LR": "RL", "RR": "RR"}
# KN5 (Y up, +Z forward, +X left) -> vehicle space (Z up, -Y forward, +X left)
AXES = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)  # row vectors


def convert(points):
    return points @ AXES


def texture_ext(data):
    if data[:4] == b"DDS ":
        return ".dds"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:2] == b"\xff\xd8":
        return ".jpg"
    if data[:2] == b"BM":
        return ".bmp"
    return ".tga"


def _skin_files(car_dir, skin):
    folder = Path(car_dir) / "skins" / skin
    if not skin or not folder.is_dir():
        return {}
    return {p.name.lower(): p for p in folder.iterdir() if p.is_file()}


def _ancestors(model, index):
    return [model.nodes[index].name] + model.path(model.nodes[index].parent)[::-1]


def _classify(chain, material):
    """(role, wheel_key, movable_key, drop_reason) from the node chain, leaf first."""
    upper = [n.upper() for n in chain]
    for name in upper:
        if re.search(r"^(COCKPIT_LR|STEER_LR)$", name):
            return "", "", "", "low-detail cockpit duplicate"
        if re.search(r"RIM_?BLUR|BLUR_?RIM", name):
            return "", "", "", "motion-blur rim"
        if re.search(r"^DAMAGE|DAMAGE_GLASS|^GLASS_DAMAGE", name):
            return "", "", "", "damage overlay"
    if re.search(r"blur", material.name, re.I) and material.blend:
        return "", "", "", "motion-blur overlay"
    wheel, role = "", ""
    # the WHEEL_xx / SUSP_xx node says which corner a part belongs to; part names are free
    # text and are sometimes copied from another corner ("Tyre_RF" under WHEEL_LR)
    owner = next((WHEEL_CODE[m.group(1)] for name in reversed(upper)
                  if (m := re.match(r"^(?:WHEEL|DISC|SUSP|HUB)_(LF|RF|LR|RR)\d*$", name))), "")
    for name in upper:
        m = re.match(r"^(WHEEL|DISC|SUSP|TYRE|RIM|HUB)_(LF|RF|LR|RR)(\d*)", name)
        if m:
            wheel = owner or WHEEL_CODE[m.group(2)]
            kind = m.group(1)
            if kind == "DISC":
                role = "disc"
            elif kind in ("SUSP", "HUB"):
                joined = " ".join(upper) + " " + material.name.upper()
                role = "caliper" if re.search(r"CALIP|PINZA", joined) else "hub"
            elif kind == "TYRE" or material.shader.lower() == "kstyres":
                role = "tyre"
            elif kind == "RIM":
                role = "rim"
            if role:
                return role, wheel, "", ""
            looks_tyre = re.search(r"TYRE|TIRE(?![A-Z])|TIRE_", " ".join(upper) + " " + material.name.upper())
            role = "tyre" if material.shader.lower() == "kstyres" or looks_tyre else "rim"
            return role, wheel, "", ""
    for name in upper:
        if name == "STEER_HR":
            return "steering_wheel", "", "steering_wheel", ""
        m = re.match(r"^DOOR_?(L|R|LEFT|RIGHT)(?![A-Z])", name)
        if m and not re.search(r"ARM|HANDLE_IN|LIGHT|LAMP", name):
            return "door", "", f"door_{m.group(1)[0]}", ""
        if re.match(r"^(MOTOR)?_?(HOOD|BONNET)|^MOTORHOOD", name):
            return "hood", "", "hood", ""
        if re.match(r"^(TRUNK|BOOT|MOTORBOOT|REAR_?HATCH)", name):
            return "trunk", "", "trunk", ""
        if re.match(r"^(REAR_?)?(WING|SPOILER)(_|\d|$)", name):
            return "spoiler", "", "spoiler", ""
        if name.startswith("COCKPIT"):
            return "interior", "", "", ""
    return "body", "", "", ""


def _material_spec(asset, material, category, group, model, skin):
    key = material.name + (f"@{group}" if group else "")
    if key in asset.materials:
        return key
    shader = material.shader.lower()
    spec = MaterialSpec(key, category=category, source=f"{material.name} [{material.shader}]")
    diffuse = material.value("ksDiffuse", 0.4)
    ambient = material.value("ksAmbient", 0.4)
    exponent = material.value("ksSpecularEXP", 20.0)
    specular = material.value("ksSpecular", 0.2)
    spec.roughness = float(np.clip((2.0 / (max(exponent, 1) + 2)) ** 0.25, 0.08, 0.9))

    def use(sampler):
        name = material.textures.get(sampler, "")
        if not name:
            return ""
        override = skin.get(name.lower())
        if override is not None:
            asset.textures[name] = str(override)
        elif name in model.textures and model.textures[name]:
            asset.textures.setdefault(name, (texture_ext(model.textures[name]), model.textures[name]))
        else:
            asset.diagnostics.missing.append(f"texture {name} (material {material.name})")
            return ""
        return name

    spec.base_tex = use("txDiffuse")
    # damage shaders keep the crumple map in txNormal; it must not apply to an intact car
    spec.normal_tex = "" if "damage" in shader else use("txNormal")
    if "multimap" in shader:
        spec.maps_tex = use("txMaps")
        if material.value("useDetail") >= 0.5:
            spec.detail_tex = use("txDetail")
            spec.detail_scale = material.value("detailUVMultiplier", 1.0)
        if spec.maps_tex:
            spec.uncertain.append("txMaps read as R=specular, G=gloss, B=reflection (ksPerPixelMultiMap convention)")
    # AC colours are authored against ksAmbient+ksDiffuse; textureless parts need a value
    level = float(np.clip((diffuse + ambient) * 0.5, 0.02, 0.8))
    spec.base_color = (level, level, level)
    transparent = material.blend == 1
    if category == "glass":
        spec.roughness, spec.alpha = 0.02, 0.25
        spec.alpha_from_base = bool(spec.base_tex)
    elif transparent or material.alpha_tested:
        spec.alpha_from_base = bool(spec.base_tex)
        spec.alpha_clip = material.alpha_tested
    if category == "paint":
        spec.coat, spec.roughness, spec.metallic = 1.0, 0.35, 0.3
    elif category == "chrome":
        spec.metallic, spec.roughness = 1.0, 0.06
        spec.base_color = (0.8, 0.8, 0.82)
    elif category in ("metal", "rim"):
        spec.metallic = 0.85
        spec.roughness = max(spec.roughness, 0.28)
    elif category == "disc":
        spec.metallic, spec.roughness = 1.0, 0.4
    elif category == "carbon":
        spec.coat, spec.roughness = 0.8, 0.3
    elif category in ("rubber", "tyre"):
        spec.roughness = 0.85
    elif category in ("leather", "fabric"):
        spec.roughness = 0.65 if category == "leather" else 0.9
    elif specular > 0.8 and exponent > 100:
        spec.roughness = 0.12
    emissive = material.color("ksEmissive")
    if group:
        spec.light_group = group
        tint = {"head": (1.0, 0.95, 0.85), "high": (1.0, 0.97, 0.92), "drl": (0.9, 0.95, 1.0),
                "tail": (1.0, 0.02, 0.01), "brake": (1.0, 0.02, 0.01), "reverse": (1.0, 0.95, 0.9),
                "indicator_l": (1.0, 0.45, 0.0), "indicator_r": (1.0, 0.45, 0.0),
                "fog": (1.0, 0.9, 0.7)}.get(group, (1.0, 0.9, 0.75))
        spec.emissive = tint
    elif max(emissive) > 0.05:
        peak = max(max(emissive), 1.0)
        spec.emissive = tuple(float(c / peak) for c in emissive)
    asset.materials[key] = spec
    return key


def _wheel_def(asset, model, key, node_name):
    node = next((n for n in model.nodes if n.name.upper() == node_name), None)
    tyres = [m for m in asset.meshes if m.wheel == key and m.role == "tyre"]
    spinning = tyres or [m for m in asset.meshes if m.wheel == key and m.role == "rim"]
    if not spinning:
        return None
    points = np.vstack([m.positions for m in spinning])
    if node is not None:
        centre = convert(node.matrix[3, :3])
        confidence, source = 1.0, "KN5 wheel node"
    else:
        centre = (points.min(0) + points.max(0)) / 2
        confidence, source = 0.7, "tyre bounding box"
    radius = float(np.percentile(np.hypot(points[:, 1] - centre[1], points[:, 2] - centre[2]), 99.8))
    width = float(np.ptp(points[:, 0]))
    rim = [m.positions for m in asset.meshes if m.wheel == key and m.role == "rim"]
    rim_radius = 0.0
    if rim:
        r = np.vstack(rim)
        rim_radius = float(np.hypot(r[:, 1] - centre[1], r[:, 2] - centre[2]).max())
    if not tyres:
        confidence *= 0.6
    return WheelDef(key, tuple(float(v) for v in centre), radius, width, rim_radius, confidence, source)


def normal_agreement(meshes):
    """Share of triangles whose stored vertex normals match their real facing.
    Near 1 for a normal model; protected mods with scrambled positions are near 0.3."""
    agree = total = 0
    for mesh in meshes:
        if mesh.normals is None or not len(mesh.triangles):
            continue
        corners = mesh.positions[mesh.triangles]
        face = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        stored = mesh.normals[mesh.triangles].mean(axis=1)
        sizes = np.linalg.norm(face, axis=1) * np.linalg.norm(stored, axis=1)
        valid = sizes > 1e-10
        agree += int((np.abs((face[valid] * stored[valid]).sum(axis=1)) > 0.8 * sizes[valid]).sum())
        total += int(valid.sum())
    return agree / total if total > 500 else 1.0


def load(car_dir, skin="", lod=0, include_collision=False):
    started = time.perf_counter()
    car_dir = Path(car_dir)
    meta = ac_data.metadata(car_dir)
    asset = VehicleAsset("AC", car_dir.name, meta["name"], meta["brand"], meta["name"], meta["year"])
    diag = asset.diagnostics

    files = ac_data.model_files(car_dir)
    if not files:
        raise kn5.Kn5Error("no visual KN5 model in this folder (data-only or protected mod)")
    label, path = files[min(lod, len(files) - 1)]
    asset.lod = f"{label} ({path.name})"
    available = ac_data.skins(car_dir)
    if not skin and available:
        skin = available[0]["id"]
    asset.skin = skin
    skin_files = _skin_files(car_dir, skin)

    model = kn5.parse(path.read_bytes())
    diag.info.update({"Model file": path.name, "KN5 version": model.version, "Skin": skin or "-"})

    dropped = {}
    for index, node in enumerate(model.nodes):
        if node.positions is None or node.triangles is None or not len(node.triangles):
            continue
        material = model.materials[node.material] if 0 <= node.material < len(model.materials) else None
        if material is None:
            diag.warn(f"{node.name}: invalid material index")
            continue
        chain = _ancestors(model, index)
        role, wheel, movable, drop = _classify(chain, material)
        if not drop and not (node.renderable and node.active):
            drop = "hidden in source"
        if drop:
            dropped[drop] = dropped.get(drop, 0) + 1
            continue
        used = np.unique(node.triangles)
        remap = np.zeros(len(node.positions), dtype=np.int64)
        remap[used] = np.arange(len(used))
        positions = convert(node.positions[used])
        uv = node.uvs[used].copy()
        uv[:, 1] = 1.0 - uv[:, 1]
        mesh = MeshData(node.name, positions, remap[node.triangles], "",
                        normals=convert(node.normals[used]), uvs=[("UVMap", uv)],
                        role=role, wheel=wheel, movable=movable, node_path="/".join(chain[::-1]))

        text = " ".join(chain) + " " + material.name
        category = common.category_from_name(material.name)
        if role == "tyre" or material.shader.lower() == "kstyres":
            category = "tyre"
        elif material.shader.lower() == "ksbrakedisc":
            category = "disc"
        elif material.shader.lower() == "kswindscreen":
            category = "glass"
        elif "damage" in material.shader.lower() and role in ("body", "door", "hood", "trunk", "spoiler"):
            category = "paint"
        elif category == "generic":
            category = common.category_from_name(material.textures.get("txDiffuse", ""))
        if category == "generic" and role in ("rim", "disc", "caliper", "interior"):
            category = role
        if category == "paint" and role in ("interior", "steering_wheel"):
            category = "plastic"

        group = ""
        centre = positions.mean(0)
        lamp = re.search(r"light|lamp|led|faro|stop|indicator|blinker", text, re.I)
        if lamp and role not in ("interior", "tyre", "rim") and abs(centre[1]) > 0.9:
            if category == "glass":
                category, mesh.role = "lens", "light"
            else:
                group = common.light_group(text, centre)
                if group:
                    category, mesh.role = "emissive", "light"
        if category == "glass" and mesh.role == "body":
            mesh.role = "glass"
        mesh.material = _material_spec(asset, material, category, group, model, skin_files)
        asset.meshes.append(mesh)

    if not asset.meshes:
        raise kn5.Kn5Error("model contains no usable geometry")
    if normal_agreement(asset.meshes) < 0.6:
        raise kn5.Kn5Error("this mod's geometry is scrambled (a protected model): it cannot be used. "
                           "Apex Studio does not undo protections.")
    for reason, n in sorted(dropped.items()):
        diag.info[f"Skipped ({reason})"] = n

    _finalise(asset, model, car_dir)
    interior.apply(asset, model, car_dir)

    if include_collision and (car_dir / "collider.kn5").is_file():
        try:
            col = kn5.parse((car_dir / "collider.kn5").read_bytes())
            for node in col.nodes:
                if node.positions is not None and len(node.triangles):
                    asset.materials.setdefault("APX_collision", MaterialSpec("APX_collision", "black"))
                    asset.meshes.append(MeshData(node.name, convert(node.positions), node.triangles,
                                                 "APX_collision", role="collision", visible=False))
        except kn5.Kn5Error as exc:
            diag.warn(f"collision model unreadable: {exc}")

    diag.imported.append(f"{len(asset.meshes)} meshes, {len(asset.materials)} materials, "
                         f"{len(asset.textures)} textures")
    diag.duration = time.perf_counter() - started
    return asset


def _finalise(asset, model, car_dir):
    diag = asset.diagnostics
    data = car_dir / "data"
    if (car_dir / "data.acd").is_file() and not data.is_dir():
        diag.unsupported.append("data.acd is packed and left untouched; rig values come from geometry")

    for code, key in WHEEL_CODE.items():
        wheel = _wheel_def(asset, model, key, f"WHEEL_{code}")
        if wheel is None:
            diag.warn(f"wheel {key} not detected; assign it manually in the Rig panel")
        else:
            asset.wheels[key] = wheel

    for key in sorted({m.movable for m in asset.meshes if m.movable}):
        parts = [m for m in asset.meshes if m.movable == key]
        points = np.vstack([m.positions for m in parts])
        kind = key.split("_")[0]
        if key == "steering_wheel":
            node = next(n for n in model.nodes if n.name.upper() == "STEER_HR")
            pivot = convert(node.matrix[3, :3])
            centre = (points.min(0) + points.max(0)) / 2
            if np.linalg.norm(pivot - centre) > 0.15:
                pivot = centre
            _, _, vt = np.linalg.svd(points - points.mean(0), full_matrices=False)
            axis = vt[2] if vt[2][1] > 0 else -vt[2]  # column points back to the driver
            asset.movables[key] = MovablePart(key, tuple(map(float, pivot)), tuple(map(float, axis)),
                                              0.0, 0.9, "STEER_HR node + plane fit")
        else:
            pivot, axis, angle = common.hinge_for(kind, points)
            asset.movables[key] = MovablePart(key, tuple(map(float, pivot)), axis, angle, 0.6,
                                              "bounding-box hinge estimate")

    asset.exhaust_locations = common.find_exhausts(
        asset.meshes, lambda m: f"{m.node_path} {m.material}")
    if not asset.exhaust_locations:
        diag.warn("exhaust tips not identified; a default emitter is placed at the rear")

    car_ini = ac_data.read_ini(data / "car.ini")
    controls = car_ini.get("CONTROLS", {})
    lock = ac_data.fnum(controls, "STEER_LOCK")
    ratio = ac_data.fnum(controls, "STEER_RATIO")
    if lock and ratio:
        asset.steering_ratio = abs(ratio)
        asset.max_steer = float(np.radians(abs(lock / ratio)))
        diag.imported.append("steering lock and ratio from data/car.ini")
    tyres = ac_data.read_ini(data / "tyres.ini")
    for key in asset.wheels:
        section = tyres.get("FRONT" if key.startswith("F") else "REAR", {})
        radius = ac_data.fnum(section, "RADIUS")
        if radius and abs(radius - asset.wheels[key].radius) < 0.08:
            asset.wheels[key].radius = radius
            asset.wheels[key].source += " + tyres.ini"
