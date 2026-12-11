# SPDX-License-Identifier: GPL-3.0-or-later
"""Index a track layout without decoding its geometry, choose what to import,
and decode only that (no bpy). Source files are memory-mapped read only."""
import mmap
import re
from dataclasses import dataclass, field

import numpy as np

from ..importers.assetto_corsa import ac_data, kn5
from . import classify, textures

# KN5 (Y up, +Z forward, +X left) -> vehicle space, as column vectors
AXES = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)
SPAWNS = re.compile(r"^AC_(START|PIT|HOTLAP_START|AB_START|AB_FINISH|TIME)(?:_(\d+))?(?:_([LR]))?$")


class Protected(kn5.Kn5Error):
    pass


@dataclass
class MeshInfo:
    model: int
    name: str
    chain: tuple
    material: int
    category: str
    evidence: str
    surface: str
    triangles: int
    vertices: int
    center: tuple         # vehicle space
    radius: float
    renderable: bool
    active: bool
    lod_in: float
    kind: int
    spans: tuple
    matrix: np.ndarray    # KN5 world transform, row-vector convention
    transparent: bool = False


@dataclass
class FileIndex:
    path: object
    materials: list
    textures: dict        # name -> (offset, size, width, height, identity)


@dataclass
class TrackIndex:
    files: list = field(default_factory=list)
    meshes: list = field(default_factory=list)
    spawns: list = field(default_factory=list)  # (kind, number, side, position, forward)
    notes: list = field(default_factory=list)
    surfaces: tuple = ()


def open_map(path):
    with open(path, "rb") as handle:
        return mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)


def surfaces_of(layout):
    """{KEY: is valid track} from the layout's surfaces.ini."""
    out = {}
    for _section, values in ac_data.read_ini(layout.folder / "data" / "surfaces.ini").items():
        upper = {k.upper(): v for k, v in values.items()}
        key = upper.get("KEY", "").strip().upper()
        if key:
            out[key] = upper.get("IS_VALID_TRACK", "0").strip().startswith("1")
    return out


def _placement(model):
    """Row-vector matrix of a models.ini POSITION/ROTATION entry."""
    out = np.eye(4)
    if model.heading:
        a = np.radians(model.heading)
        c, s = np.cos(a), np.sin(a)
        out[0, :3], out[2, :3] = (c, 0, -s), (s, 0, c)
    out[3, :3] = model.position
    return out


def build(layout, progress=None):
    """Index every model of `layout`. Unreadable files are reported, not fatal."""
    surfaces = surfaces_of(layout)
    index = TrackIndex(surfaces=tuple(surfaces))
    index.notes += layout.notes
    protected, total = [], 0
    for number, model in enumerate(layout.models):
        try:
            data = open_map(model.path)
            total += len(data)
            if kn5.is_protected(data):
                protected.append((model.path.name, len(data)))
                continue
            parsed = kn5.parse(data, geometry=False, keep_textures=False)
        except (OSError, ValueError) as exc:
            index.notes.append(f"{model.path.name}: not imported ({exc})")
            continue
        spans = {}
        for name, (offset, size) in parsed.texture_spans.items():
            blob = data[offset:offset + size]
            width, height = textures.dimensions(blob)
            spans[name] = (offset, size, width, height, textures.identity(blob))
        file_number = len(index.files)
        index.files.append(FileIndex(model.path, parsed.materials, spans))
        placement = _placement(model)
        placed = bool(model.heading) or any(model.position)
        for node in parsed.nodes:
            matrix = node.matrix @ placement if placed else node.matrix
            if node.kind == 1:
                match = SPAWNS.match(node.name)
                if match:
                    position = (np.append(matrix[3, :3], 1.0) @ AXES.T)[:3]
                    forward = (np.append(matrix[2, :3], 0.0) @ AXES.T)[:3]
                    size = np.linalg.norm(forward)
                    index.spawns.append((match[1], int(match[2] or 0), match[3] or "",
                                         tuple(map(float, position)),
                                         tuple(map(float, forward / size if size > 1e-6 else (0, -1, 0)))))
                continue
            if not node.vertex_count or not node.triangle_count:
                continue
            if not 0 <= node.material < len(parsed.materials):
                index.notes.append(f"{node.name}: invalid material, skipped")
                continue
            material = parsed.materials[node.material]
            chain = [node.name] + parsed.path(node.parent)[::-1]
            category, evidence, surface = classify.classify(
                chain, material.name, material.shader, material.textures.get("txDiffuse", ""),
                node.renderable, index.surfaces, surfaces)
            if node.kind == 2:
                centre = np.array(node.center) @ placement[:3, :3] + placement[3, :3]
                radius = node.radius
            else:
                offset, size = node.spans[0], node.spans[1]
                points = np.frombuffer(data, "<f4", size // 4, offset).reshape(node.vertex_count, -1)[:, :3]
                middle = (points.min(0) + points.max(0)) / 2
                radius = float(np.linalg.norm(points - middle, axis=1).max())
                centre = middle @ placement[:3, :3] + placement[3, :3]
                matrix = placement
            index.meshes.append(MeshInfo(
                file_number, node.name, tuple(chain), node.material, category, evidence, surface,
                node.triangle_count, node.vertex_count, (float(centre[0]), float(-centre[2]), float(centre[1])),
                float(radius), node.renderable, node.active, node.lod_in, node.kind, node.spans, matrix,
                node.transparent))
        if progress:
            progress((number + 1) / len(layout.models), model.path.name)
    if protected:
        names = ", ".join(n for n, _size in protected[:4]) + ("..." if len(protected) > 4 else "")
        if sum(size for _n, size in protected) > total / 2:
            raise Protected(f"This track is protected ({len(protected)} encrypted file(s): {names}). "
                            "Its geometry and textures are decoys; Apex Studio does not undo protections.")
        index.notes.append(f"{len(protected)} protected file(s) left out: {names}")
    return index


@dataclass
class Options:
    categories: frozenset = frozenset(c for c in classify.CATEGORIES if c != "Collision")
    road_physics: bool = True     # the invisible drivable surfaces, for road snapping
    collision: bool = False       # every other collision mesh
    files: frozenset = None       # file names to keep, None = all
    center: tuple = None          # (x, y) of an area import
    radius: float = 0.0
    texture_limit: int = 2048     # 0 = as shipped


def select(index, options):
    """(chosen meshes, {reason: count left out})."""
    chosen, skipped = [], {}

    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1

    for mesh in index.meshes:
        if not mesh.active:
            skip("switched off in the track")
        elif any(SPAWNS.match(name) for name in mesh.chain):
            skip("game markers")
        elif options.files is not None and index.files[mesh.model].path.name not in options.files:
            skip("file not selected")
        elif mesh.lod_in > 0:
            skip("distant level of detail")
        elif mesh.category == "Collision" and not (options.collision or
                                                   (options.road_physics and mesh.surface == "road")):
            skip("collision mesh")
        elif mesh.category != "Collision" and mesh.category not in options.categories:
            skip(f"{mesh.category} not selected")
        elif (options.center is not None and options.radius > 0
              and np.hypot(mesh.center[0] - options.center[0], mesh.center[1] - options.center[1])
              - mesh.radius > options.radius):
            skip("outside the area")
        else:
            chosen.append(mesh)
    return chosen, skipped


def texture_names(material):
    """Samplers the Blender material actually uses."""
    shader = material.shader.lower()
    names = ["txDiffuse", "txNormal"]
    if "multilayer" in shader:
        names += ["txMask", "txDetailR", "txDetailG", "txDetailB", "txDetailA"]
    elif material.value("useDetail") >= 0.5:
        names.append("txDetail")
    return [(n, material.textures[n]) for n in names if material.textures.get(n)]


def estimate(index, meshes, texture_limit):
    """What the import will cost, from the index alone."""
    materials, images = set(), {}
    for mesh in meshes:
        materials.add((mesh.model, mesh.material))
    for model, number in materials:
        file = index.files[model]
        for _sampler, name in texture_names(file.materials[number]):
            entry = file.textures.get(name)
            if entry:
                images[entry[4]] = textures.memory(entry[2], entry[3], texture_limit)
    triangles = sum(m.triangles for m in meshes)
    vertices = sum(m.vertices for m in meshes)
    return {"objects": len(meshes), "triangles": triangles, "vertices": vertices,
            "materials": len(materials), "textures": len(images), "texture_bytes": sum(images.values()),
            # measured on Blender 5.3 imports: roughly this much per triangle for mesh data
            "geometry_bytes": triangles * 130}


def geometry(mesh, data):
    """(positions, normals, uvs, triangles, matrix) of one indexed mesh, in the
    object's local space with the 4x4 column matrix that places it."""
    vertex_at, vertex_size, index_at, index_size = mesh.spans
    raw = np.frombuffer(data, "<f4", vertex_size // 4, vertex_at).reshape(mesh.vertices, -1)
    rotate = AXES[:3, :3]
    positions = raw[:, 0:3].astype(np.float64) @ rotate.T
    normals = raw[:, 3:6].astype(np.float64) @ rotate.T
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.nan_to_num(normals / np.where(length > 1e-8, length, 1))
    uvs = raw[:, 6:8].astype(np.float32)
    uvs[:, 1] = 1.0 - uvs[:, 1]
    triangles = np.frombuffer(data, "<u2", index_size // 2, index_at).astype(np.int32)
    triangles = triangles[:len(triangles) // 3 * 3].reshape(-1, 3)
    if len(triangles) and triangles.max() >= mesh.vertices:
        raise kn5.Kn5Error(f"{mesh.name}: index out of range")
    matrix = AXES @ mesh.matrix.T @ AXES.T
    return positions, normals, uvs, triangles, matrix
