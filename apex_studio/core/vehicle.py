# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-independent vehicle representation shared by every importer (no bpy).

Vehicle space: metres, Z up, forward = -Y, left = +X, ground at Z = 0.
"""
from dataclasses import dataclass, field

import numpy as np

WHEEL_KEYS = ("FL", "FR", "RL", "RR")

# Material categories understood by the material studio and Style Lab
CATEGORIES = (
    "paint", "paint_secondary", "livery", "carbon", "chrome", "metal", "plastic", "rubber",
    "tyre", "leather", "fabric", "glass", "glass_tint", "lens", "emissive", "disc",
    "caliper", "rim", "interior", "display", "mirror", "black", "generic",
)

# Mesh roles
ROLES = (
    "body", "interior", "glass", "light", "tyre", "rim", "disc", "caliper", "hub",
    "steering_wheel", "door", "hood", "trunk", "spoiler", "window", "wiper", "pedal",
    "shifter", "suspension", "exhaust", "collision", "handbrake", "other",
)

LIGHT_GROUPS = ("head", "high", "tail", "brake", "reverse", "indicator_l",
                "indicator_r", "fog", "drl", "dash", "interior")


@dataclass
class MaterialSpec:
    name: str
    category: str = "generic"
    base_color: tuple = (0.5, 0.5, 0.5)
    roughness: float = 0.5
    metallic: float = 0.0
    coat: float = 0.0
    alpha: float = 1.0
    # texture keys into VehicleAsset.textures
    base_tex: str = ""
    normal_tex: str = ""
    rmao_tex: str = ""        # R roughness, G metallic, B AO (ForzaTech)
    maps_tex: str = ""        # R specular, G gloss, B reflection (Assetto Corsa txMaps)
    alpha_tex: str = ""
    emissive_tex: str = ""
    detail_tex: str = ""      # AC paint/detail layer, blended by base alpha
    detail_scale: float = 1.0
    tint_base: bool = False   # multiply base_tex by base_color
    uv_map: str = ""          # UV layer used by tiled maps ("" = first)
    uv_scale: tuple = (1.0, 1.0)
    roughness_shift: float = 0.0
    alpha_from_base: bool = False
    alpha_clip: bool = False
    emissive: tuple = (0.0, 0.0, 0.0)
    light_group: str = ""
    uncertain: list = field(default_factory=list)  # human-readable mapping doubts
    source: str = ""


@dataclass
class MeshData:
    name: str
    positions: np.ndarray            # (n, 3)
    triangles: np.ndarray            # (m, 3)
    material: str                    # key into VehicleAsset.materials
    normals: np.ndarray | None = None
    uvs: list = field(default_factory=list)  # [(name, (n, 2))]
    role: str = "body"
    wheel: str = ""                  # FL/FR/RL/RR
    movable: str = ""                # key into VehicleAsset.movables
    node_path: str = ""              # source hierarchy, for diagnostics
    confidence: float = 1.0
    visible: bool = True
    bone: str = ""                   # source skeleton bone, when the game has one
    weights: np.ndarray | None = None  # per vertex share of the movable (None = rigid)


@dataclass
class WheelDef:
    key: str
    center: tuple
    radius: float
    width: float
    rim_radius: float = 0.0
    confidence: float = 1.0
    source: str = ""


@dataclass
class MovablePart:
    key: str                  # e.g. door_FL, hood, trunk, steering_wheel
    pivot: tuple
    axis: tuple               # rotation axis, vehicle space
    open_angle: float = 0.0   # radians at control value 1.0
    confidence: float = 1.0
    source: str = ""
    kind: str = "hinge"       # hinge | slide | pedal | lever
    travel: float = 0.0       # slide: metres at 1.0; lever: pivot to knob length
    direction: tuple = (0.0, 0.0, -1.0)  # slide direction, vehicle space
    parent: str = ""          # movable this one rides on (a window on its door)


@dataclass
class Diagnostics:
    imported: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    unsupported: list = field(default_factory=list)
    info: dict = field(default_factory=dict)
    duration: float = 0.0

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)

    def lines(self):
        out = [f"Import duration: {self.duration:.2f} s"]
        out += [f"{k}: {v}" for k, v in self.info.items()]
        for title, items in (("Imported", self.imported), ("Missing", self.missing),
                             ("Warnings", self.warnings), ("Unsupported", self.unsupported)):
            out.append(f"--- {title} ({len(items)}) ---")
            out += [f"  {i}" for i in items]
        return out


@dataclass
class VehicleAsset:
    source_game: str                 # "AC", "FH6" or "GENERIC"
    vehicle_id: str
    display_name: str
    manufacturer: str = ""
    model: str = ""
    year: int = 0
    meshes: list = field(default_factory=list)
    materials: dict = field(default_factory=dict)   # name -> MaterialSpec
    textures: dict = field(default_factory=dict)    # key -> (extension, bytes) | file path
    wheels: dict = field(default_factory=dict)      # key -> WheelDef
    movables: dict = field(default_factory=dict)    # key -> MovablePart
    exhaust_locations: list = field(default_factory=list)  # [(x, y, z)]
    paint_options: list = field(default_factory=list)      # [(name, (r, g, b))]
    skin: str = ""
    lod: str = ""
    steering_ratio: float = 14.0
    max_steer: float = 0.611          # road-wheel radians
    diagnostics: Diagnostics = field(default_factory=Diagnostics)
    anchors: dict = field(default_factory=dict)       # driver contact points, vehicle space
    transmission: dict = field(default_factory=dict)  # type, gears, source
    engine: dict = field(default_factory=dict)        # layout, aspiration, source

    def capabilities(self):
        caps = {f"wheel_{k}" for k in self.wheels}
        caps |= set(self.movables)
        if self.exhaust_locations:
            caps.add("exhaust")
        caps |= {f"light_{m.light_group}" for m in self.materials.values() if m.light_group}
        return caps

    def bounds(self):
        pts = [m.positions for m in self.meshes if m.visible and len(m.positions)]
        if not pts:
            return np.zeros(3), np.zeros(3)
        return (np.min([p.min(0) for p in pts], axis=0),
                np.max([p.max(0) for p in pts], axis=0))

    def validate(self):
        """Return a list of problems that would block a correct rig."""
        problems = []
        if not self.meshes:
            problems.append("no geometry")
        for k in WHEEL_KEYS:
            w = self.wheels.get(k)
            if w is None:
                problems.append(f"wheel {k} not detected")
                continue
            if not 0.15 <= w.radius <= 1.2:
                problems.append(f"wheel {k} radius {w.radius:.2f} m is implausible")
            if not any(m.wheel == k for m in self.meshes):
                problems.append(f"wheel {k} has no geometry assigned")
        if {"FL", "FR"} <= set(self.wheels) and self.wheels["FL"].center[0] <= self.wheels["FR"].center[0]:
            problems.append("front wheels are mirrored (left/right swapped)")
        if {"FL", "RL"} <= set(self.wheels) and self.wheels["FL"].center[1] >= self.wheels["RL"].center[1]:
            problems.append("front axle is behind the rear axle")
        return problems
