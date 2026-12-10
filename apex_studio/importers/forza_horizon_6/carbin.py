# SPDX-License-Identifier: GPL-3.0-or-later
"""ForzaTech .carbin scene parser (Horizon series, versions 5-7).

Ported from ForzaTechStudio's CarbinParser (MIT, (c) 2023 Nenkai),
itself building on Doliman100's research. See THIRD_PARTY_NOTICES.md.
"""
from dataclasses import dataclass, field

import numpy as np

from .bundle import FormatError, Reader

# CCarParts (v1 numbering, as stored by Horizon titles)
PART_NAMES = [
    "Engine", "Drivetrain", "CarBody", "Motor", "Brakes", "SpringDamper", "AntiSwayFront",
    "AntiSwayRear", "TireCompound", "RearWing", "RimSizeFront", "RimSizeRear", "Camshaft",
    "Valves", "Displacement", "PistonsCompression", "FuelSystem", "Ignition", "Exhaust",
    "Intake", "Flywheel", "Manifold", "RestrictorPlate", "OilCooling", "SingleTurbo",
    "TwinTurbo", "QuadTurbo", "SuperchargerCSC", "SuperchargerDSC", "Intercooler", "Clutch",
    "Transmission", "Driveline", "Differential", "FrontBumper", "RearBumper", "Hood",
    "SideSkirts", "TireWidthFront", "TireWidthRear", "WeightReduction", "ChassisStiffness",
    "MotorParts", "WheelStyle", "Aspiration",
]


def part_name(index):
    return PART_NAMES[index] if 0 <= index < len(PART_NAMES) else f"Part{index}"


@dataclass
class RenderModel:
    path: str
    matrix: np.ndarray
    lod_flags: int
    bone: str
    bone_id: int
    draw_groups: int
    snap_to_parent: bool = False
    part: str = ""
    upgrade_ids: list = field(default_factory=list)
    stock: bool = True


@dataclass
class Upgrade:
    ident: int
    level: int
    stock: bool
    car_body: int


@dataclass
class UpgradablePart:
    part: str
    upgrades: list
    models: list


@dataclass
class CarScene:
    version: int
    ordinal: int
    name: str
    skeleton: str
    fixed: list      # RenderModel
    upgradable: list  # UpgradablePart

    def stock_models(self):
        """Every model of the factory configuration."""
        out = list(self.fixed)
        body = None
        for p in self.upgradable:
            if p.part == "CarBody":
                stock = [u for u in p.upgrades if u.stock]
                body = stock[0].ident if stock else None
        for p in self.upgradable:
            stock = [u for u in p.upgrades if u.stock]
            if body is not None and len(stock) > 1:
                stock = [u for u in stock if u.car_body in (body, -1)] or stock
            ids = {u.ident for u in stock}
            out += [m for m in p.models if (not m.upgrade_ids and m.stock) or ids.intersection(m.upgrade_ids)]
        return out


def _model(r, scene_version):
    version = r.u16()
    if not 5 <= version <= 21:
        raise FormatError(f"unsupported render model version {version} at {r.pos}")
    path = r.string()
    matrix = np.array(r.unpack("<16f")).reshape(4, 4)
    lod = r.u16()
    bone = r.string()
    bone_id = r.s16()
    snap = bool(r.u8())
    groups = r.s32()
    if version < 9:
        r.string()
    for _ in range(r.u32()):  # material overrides
        r.string()
        r.raw(r.u32())
    for _ in range(r.u32()):  # paintable material indexes
        r.string()
        r.skip(8 if version >= 21 else 4)
    if version >= 6 and r.u8():
        r.skip(8)
    if version >= 8:
        r.skip(4)
    if version >= 9:
        for _ in range(r.u32()):  # AO map infos
            ao_version = r.u16()
            r.string()
            r.skip(8)
            r.skip(16 if ao_version >= 2 else 3)
            r.skip(1)
            if ao_version >= 3:
                r.skip(2)
    if version >= 10:
        r.skip(1)
    if version >= 11:
        r.skip(2 + 16)
    if version >= 12:
        r.string()
    if version >= 13:
        r.skip(16)
    if version >= 14:
        r.skip(20)
    if version >= 15:
        r.skip(4)
    if version >= 16:
        r.skip(16 * r.u32())
    if version >= 17:
        r.skip(1)
    if version >= 18:
        r.skip(4)
    if version >= 21:
        r.skip(4)
        r.string()
    return RenderModel(path, matrix, lod, bone, bone_id, groups, snap)


def parse(data):
    r = Reader(data)
    version = r.u16()
    if not 5 <= version <= 7:
        raise FormatError(f"unsupported carbin version {version} (expected Horizon 5-7)")
    r.skip(16 + 1)  # build guid, strict flag
    ordinal = r.u32()
    name = r.string()
    skeleton = r.string()
    r.skip(2)  # LOD flags
    fixed = []
    for _ in range(r.u32()):
        part_type = r.u8()
        part_version = r.u16()
        r.skip(4)
        for _ in range(r.u32()):
            m = _model(r, version)
            m.part = part_name(part_type)
            fixed.append(m)
        if part_version >= 2:
            r.skip(32)
    upgradable = []
    for _ in range(r.u32()):
        part_version = r.u16()
        part = part_name(r.u32())
        upgrades, models = [], []
        for _ in range(r.u32()):
            upgrade_version = r.u16()
            level, stock = r.u8(), bool(r.u8())
            ident, body = r.s32(), r.s32()
            r.skip(1)
            upgrades.append(Upgrade(ident, level, stock, body))
            if upgrade_version < 3:
                for _ in range(r.u32()):
                    m = _model(r, version)
                    m.part, m.upgrade_ids, m.stock = part, [ident], stock
                    models.append(m)
            if upgrade_version >= 2:
                r.skip(32)
        if part_version >= 3:
            for _ in range(r.u32()):
                ids = [r.s32() for _ in range(r.u32())]
                m = _model(r, version)
                m.part, m.upgrade_ids = part, ids
                m.stock = any(u.stock and u.ident in ids for u in upgrades)
                models.append(m)
        upgradable.append(UpgradablePart(part, upgrades, models))
    return CarScene(version, ordinal, name, skeleton, fixed, upgradable)
