# SPDX-License-Identifier: GPL-3.0-or-later
"""Sort track meshes into categories (no bpy).

Two kinds of evidence, never mixed up: Assetto Corsa's own physics naming
("1ROAD..", "2GRASS..", surfaces.ini) and shaders are *declared* by the track;
everything else is a *guess* from names, and is reported as such.
"""
import re

CATEGORIES = ("Road", "Terrain", "Buildings", "Vegetation", "Props", "Barriers", "Lights", "Collision", "Other")

# surface key prefixes (after the leading digit) that are always these
_ROAD = ("ROAD", "ASPH", "TARM", "TRM", "KERB", "CURB", "PIT", "TMAC", "RUMBLE", "DRTRD", "START")
_TERRAIN = ("GRASS", "SAND", "GRAVEL", "DIRT", "OUT", "MUD", "SNOW", "ASTRO", "CUT", "OFF", "ROFF")
_BARRIER = ("WALL", "BARRIER", "ARMCO", "FENCE")

_NAMES = [
    ("Vegetation", r"(?<!s)tree|bush|veget|foliage|forest|palm|leaf|leaves|shrub|plant|hedge|bamboo|grass_?fx"),
    ("Lights", r"street_?l|lamp|lantern|neon|light_?pole|floodl|spotl|bulb|\blights?\b|_light"),
    ("Barriers", r"barrier|guard_?rail|\brail|fence|armco|tyre_?wall|tire_?wall|\bwall|catch|jersey"),
    ("Buildings", r"build|house|\bcity\b|tribun|grand_?stand|\bstand|garage|tower|bridge|tunnel|hangar|shop|"
     r"roof|apart"),
    ("Road", r"road|asphalt|asfalto|tarmac|kerb|curb|marking|\bline|skid|groove|crosswalk|pit_?lane|decal"),
    ("Terrain", r"terrain|ground|hill|mountain|rock|dirt|sand|water|\bsea\b|river|land|grass|gravel|soil|cliff"),
    ("Props", r"sign|cone|prop|crowd|people|person|spect|flag|banner|advert|vehicle|\bcar|truck|crew|bench|pole|box"),
]


def surface_key(name, surfaces=()):
    """The physics surface of a mesh name like '1ROAD_023', or ''. `surfaces`
    are the KEY values of the layout's surfaces.ini (longest match wins)."""
    match = re.match(r"^\d+\s*([A-Za-z].*)$", name)
    if not match:
        return ""
    rest = match.group(1).upper()
    for key in sorted((s.upper() for s in surfaces), key=len, reverse=True):
        if key and rest.startswith(key):
            return key
    for key in (*_ROAD, *_TERRAIN, *_BARRIER):
        if rest.startswith(key):
            return key
    return ""


def surface_kind(key, valid=None):
    """'road', 'terrain', 'barrier' or ''. `valid` maps a KEY to IS_VALID_TRACK."""
    if not key:
        return ""
    if key.startswith(_BARRIER):
        return "barrier"
    if key.startswith(_TERRAIN):
        return "terrain"
    if key.startswith(_ROAD):
        return "road"
    return "road" if (valid or {}).get(key) else "terrain"


def classify(chain, material, shader, texture, renderable, surfaces=(), valid=None):
    """(category, evidence, surface) of one mesh. `chain`: node names, leaf first.
    evidence is 'physics', 'shader', 'name' or 'none'; surface is a surface kind."""
    surface = surface_kind(surface_key(chain[0], surfaces), valid)
    if not renderable:
        return "Collision", "physics", surface
    shader = shader.lower()
    if shader.startswith(("kstree", "ksgrass")):
        return "Vegetation", "shader", ""
    if surface:
        return {"road": "Road", "terrain": "Terrain", "barrier": "Barriers"}[surface], "physics", surface
    for text in (chain[0], material, texture, " ".join(chain[1:-1])):
        lowered = re.sub(r"[_.\-]+", " ", text.lower())
        joined = text.lower()
        for category, pattern in _NAMES:
            if re.search(pattern, lowered) or re.search(pattern, joined):
                return category, "name", ""
    return "Other", "none", ""
