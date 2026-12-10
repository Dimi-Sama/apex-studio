# SPDX-License-Identifier: GPL-3.0-or-later
"""Assetto Corsa on-disk metadata (no bpy). Packed data.acd is never opened."""
import json
import re
from pathlib import Path

LOD_SUFFIX = re.compile(r"(_lod_?[b-z]|_[bcd])(?=\.kn5$)", re.I)


def read_json(path):
    """Lenient JSON: AC ui files often carry BOMs, raw newlines and stray commas."""
    try:
        text = Path(path).read_bytes()
    except OSError:
        return {}
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            decoded = text.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return {}
    for candidate in (decoded, re.sub(r",(\s*[}\]])", r"\1", decoded)):
        try:
            data = json.loads(candidate, strict=False)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            pass
    out = {}
    for key in ("name", "brand", "year", "class", "skinname"):
        m = re.search(rf'"{key}"\s*:\s*"?([^",\r\n]*)', decoded)
        if m:
            out[key] = m.group(1).strip()
    return out


def read_ini(path):
    sections, current = {}, None
    try:
        text = Path(path).read_text("utf-8", "replace")
    except OSError:
        return sections
    for line in text.splitlines():
        line = line.split(";")[0].split("//")[0].strip()
        if line.startswith("[") and "]" in line:
            current = sections.setdefault(line[1:line.index("]")].upper(), {})
        elif "=" in line and current is not None:
            key, value = line.split("=", 1)
            current[key.strip().upper()] = value.strip()
    return sections


def fnum(section, key, default=None):
    try:
        return float(section[key].split(",")[0])
    except (KeyError, ValueError, AttributeError):
        return default


def model_files(car_dir):
    """Return [(label, path)] of visual models, most detailed first."""
    car_dir = Path(car_dir)
    files = [p for p in car_dir.glob("*") if p.suffix.lower() == ".kn5" and "collider" not in p.name.lower()]
    if not files:
        return []
    lods = read_ini(car_dir / "data" / "lods.ini")
    ordered = []
    for name in sorted(lods):
        if name.startswith("LOD_"):
            target = lods[name].get("FILE", "").lower()
            ordered += [p for p in files if p.name.lower() == target and p not in ordered]
    if not ordered:
        main = [p for p in files if not LOD_SUFFIX.search(p.name)] or files
        primary = max(main, key=lambda p: p.stat().st_size)
        rest = sorted((p for p in files if LOD_SUFFIX.search(p.name)), key=lambda p: -p.stat().st_size)
        ordered = [primary] + rest + sorted(p for p in main if p != primary)
    return [(f"LOD{i}", p) for i, p in enumerate(ordered)]


def skins(car_dir):
    root = Path(car_dir) / "skins"
    out = []
    if root.is_dir():
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            ui = read_json(folder / "ui_skin.json")
            preview = folder / "preview.jpg"
            out.append({"id": folder.name, "name": ui.get("skinname") or folder.name,
                        "preview": str(preview) if preview.is_file() else ""})
    return out


def metadata(car_dir):
    car_dir = Path(car_dir)
    ui = read_json(car_dir / "ui" / "ui_car.json")
    try:
        year = int(str(ui.get("year", "")).strip()[:4])
    except ValueError:
        year = 0
    # Kunos content ships with a "ks_"/no prefix and a bundled badge; anything
    # carrying mod-tool files is treated as a mod.
    return {
        "name": str(ui.get("name") or car_dir.name),
        "brand": str(ui.get("brand") or ""),
        "year": year,
        "class": str(ui.get("class") or ""),
    }


KUNOS_IDS_PREFIX = ("ks_",)
KUNOS_BASE = {
    "abarth500", "abarth500_s1", "alfa_romeo_giulietta_qv", "alfa_romeo_giulietta_qv_le",
    "bmw_1m", "bmw_1m_s3", "bmw_m3_e30", "bmw_m3_e30_drift", "bmw_m3_e30_dtm", "bmw_m3_e30_gra",
    "bmw_m3_e30_s1", "bmw_m3_e92", "bmw_m3_e92_drift", "bmw_m3_e92_s1", "bmw_m3_gt2",
    "bmw_z4", "bmw_z4_drift", "bmw_z4_gt3", "bmw_z4_s1", "ferrari_312t", "ferrari_458",
    "ferrari_458_gt2", "ferrari_458_s3", "ferrari_599xxevo", "ferrari_f40", "ferrari_f40_s3",
    "ferrari_laferrari", "ktm_xbow_r", "lotus_2_eleven", "lotus_49", "lotus_98t",
    "lotus_elise_sc", "lotus_elise_sc_s1", "lotus_elise_sc_s2", "lotus_evora_gtc",
    "lotus_evora_gte", "lotus_evora_gte_carbon", "lotus_evora_gx", "lotus_evora_s",
    "lotus_evora_s_s2", "lotus_exige_240", "lotus_exige_240_s3", "lotus_exige_s",
    "lotus_exige_s_roadster", "lotus_exige_scura", "lotus_exige_v6_cup", "lotus_exos_125",
    "lotus_exos_125_s1", "mclaren_mp412c", "mclaren_mp412c_gt3", "mercedes_sls",
    "mercedes_sls_gt3", "p4-5_2011", "pagani_huayra", "pagani_zonda_r", "ruf_yellowbird",
    "shelby_cobra_427sc", "tatuusfa1",
}


def is_mod(car_id):
    return not (car_id.startswith(KUNOS_IDS_PREFIX) or car_id in KUNOS_BASE)
