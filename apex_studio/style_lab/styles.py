# SPDX-License-Identifier: GPL-3.0-or-later
"""Style presets (plain data). Keys match the toon node group's inputs."""

BASE = {
    "Light Threshold": 0.50, "Deep Threshold": 0.18, "Highlight Threshold": 0.86, "Hardness": 0.9,
    "Shadow Tint": (0.50, 0.48, 0.66), "Deep Tint": (0.30, 0.28, 0.45), "Highlight Color": (1.0, 0.98, 0.94),
    "Highlight Amount": 0.25, "Saturation": 1.1, "Brightness": 1.0, "Ambient": 0.0,
    "Reflection": 0.8, "Band Position": 0.22, "Band Width": 0.10, "Band Sharpness": 0.9,
    "Secondary Band": 0.5, "Horizon Contrast": 0.5, "Metal Gradient": 0.0, "Spec Dot": 0.8,
    "Rim": 0.35, "Rim Color": (0.75, 0.85, 1.0), "Glass Streaks": 0.0, "Halftone": 0.0, "AO": 0.35,
    "Glint": 0.9,  # reflections of real lights (Scene Lights mode)
}

STYLES = {
    "SEMI": {"label": "Semi-Stylized", "outline": "OFF", "values": {
        "Hardness": 0.35, "Deep Threshold": 0.22, "Reflection": 0.6, "Saturation": 1.05, "Highlight Amount": 0.18,
        "Rim": 0.2, "Shadow Tint": (0.6, 0.6, 0.7), "Deep Tint": (0.4, 0.4, 0.52)}},
    "RETRO": {"label": "Retro Cel Racer", "outline": "ARCADE", "values": {
        "Deep Threshold": -1.0, "Light Threshold": 0.52, "Hardness": 0.97, "Saturation": 1.25,
        "Highlight Color": (1.0, 0.96, 0.82), "Shadow Tint": (0.44, 0.36, 0.62), "Reflection": 1.0,
        "Band Position": 0.2, "Band Width": 0.13, "Band Sharpness": 1.0, "Rim": 0.25}},
    "MANGA": {"label": "Manga Street Racer", "outline": "HEAVY", "values": {
        "Saturation": 0.12, "Deep Threshold": 0.22, "Hardness": 1.0, "Halftone": 0.85,
        "Shadow Tint": (0.52, 0.52, 0.54), "Deep Tint": (0.16, 0.16, 0.18), "Highlight Color": (1.0, 1.0, 1.0),
        "Highlight Amount": 0.5, "Reflection": 1.0, "Rim": 0.15, "Rim Color": (1.0, 1.0, 1.0)}},
    "ANIME": {"label": "Clean Anime", "outline": "CLEAN", "values": {
        "Deep Threshold": -1.0, "Hardness": 0.85, "Shadow Tint": (0.62, 0.62, 0.82), "Saturation": 1.12,
        "Reflection": 0.75, "Secondary Band": 0.3, "Rim": 0.5, "Horizon Contrast": 0.3, "AO": 0.2}},
    "COMIC": {"label": "Comic Racer", "outline": "ARCADE", "values": {
        "Saturation": 1.45, "Hardness": 0.98, "Halftone": 0.45, "Shadow Tint": (0.42, 0.3, 0.55),
        "Deep Tint": (0.15, 0.08, 0.28), "Highlight Color": (1.0, 0.93, 0.55), "Highlight Amount": 0.4,
        "Reflection": 0.95, "Rim": 0.6, "Rim Color": (0.3, 0.8, 1.0)}},
    "SHOWCASE": {"label": "Stylized Showcase", "outline": "CLEAN", "values": {
        "Hardness": 0.65, "Deep Threshold": 0.24, "Reflection": 1.2, "Band Width": 0.16, "Secondary Band": 0.8,
        "Horizon Contrast": 0.65, "Saturation": 1.2, "Rim": 0.7, "Spec Dot": 1.0}},
}

# per material class, applied on top of the style
CLASSES = {
    "paint": {"Metal Gradient": 0.25},
    "paint_secondary": {},
    "livery": {"Reflection": 0.4, "Saturation": 1.0},
    "metallic_paint": {"Metal Gradient": 0.65, "Highlight Amount": 0.45},
    "chrome": {"Metal Gradient": 1.0, "Reflection": 1.4, "Band Width": 0.2, "Horizon Contrast": 0.95,
               "Secondary Band": 1.0, "Brightness": 1.1},
    "metal": {"Metal Gradient": 0.6, "Reflection": 0.7},
    "rim": {"Metal Gradient": 0.75, "Reflection": 0.8, "Rim": 0.15},
    "glass": {"Glint": 0.3, "Reflection": 0.6, "Glass Streaks": 0.8, "Halftone": 0.0, "AO": 0.0},
    "glass_tint": {"Glint": 0.3, "Reflection": 0.7, "Glass Streaks": 0.8, "Halftone": 0.0, "AO": 0.0},
    "lens": {"Glint": 0.8, "Reflection": 0.5, "Glass Streaks": 1.0, "Halftone": 0.0, "Brightness": 1.1},
    "rubber": {"Glint": 0.05, "Reflection": 0.0, "Spec Dot": 0.0, "Rim": 0.12, "Deep Threshold": -1.0},
    "tyre": {"Glint": 0.05, "Reflection": 0.0, "Spec Dot": 0.0, "Rim": 0.2, "Deep Threshold": -1.0},
    "plastic": {"Glint": 0.4, "Reflection": 0.12, "Spec Dot": 0.25},
    "carbon": {"Glint": 0.5, "Reflection": 0.45, "Secondary Band": 0.2, "Saturation": 0.9},
    "leather": {"Glint": 0.15, "Reflection": 0.05, "Spec Dot": 0.2, "Rim": 0.1},
    "fabric": {"Glint": 0.05, "Reflection": 0.0, "Spec Dot": 0.0, "Rim": 0.05},
    "interior": {"Glint": 0.15, "Reflection": 0.05, "Spec Dot": 0.1, "Rim": 0.08},
    "display": {"Reflection": 0.2},
    "emissive": {"Reflection": 0.3, "Brightness": 1.2, "Halftone": 0.0},
    "disc": {"Metal Gradient": 0.5, "Reflection": 0.3},
    "caliper": {"Reflection": 0.35},
    "mirror": {"Metal Gradient": 1.0, "Reflection": 1.5, "Horizon Contrast": 1.0},
    "black": {"Glint": 0.05, "Reflection": 0.0, "Spec Dot": 0.0, "Rim": 0.0, "AO": 0.0},
    "generic": {"Glint": 0.55, "Reflection": 0.2, "Spec Dot": 0.3},
}

OUTLINES = {
    # width in metres at 6 m from the camera, crease angle (rad) or None
    "OFF": None,
    "CLEAN": {"width": 0.0045, "crease": None, "color": (0.012, 0.01, 0.02)},
    "ARCADE": {"width": 0.0075, "crease": 1.05, "color": (0.004, 0.003, 0.01)},
    "MANGA": {"width": 0.0085, "crease": 0.8, "color": (0.0, 0.0, 0.0)},
    "HEAVY": {"width": 0.0135, "crease": 0.8, "color": (0.0, 0.0, 0.0)},
}


def values_for(style, category, overrides=None):
    out = dict(BASE)
    out.update(STYLES[style]["values"])
    cls = CLASSES.get(category, CLASSES["generic"])
    for name, value in cls.items():
        if name in ("Reflection", "Spec Dot", "Rim"):
            # class strength scales with how reflective the style itself is
            out[name] = value * out[name] / BASE[name]
        else:
            out[name] = value
    out.update(overrides or {})
    return out
