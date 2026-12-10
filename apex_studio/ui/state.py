# SPDX-License-Identifier: GPL-3.0-or-later
"""Add-on preferences, the catalogue cache and detection results (session state)."""
from pathlib import Path

import bpy
import bpy.utils.previews

from ..core import catalogue, steam
from ..materials import pbr

PACKAGE = __package__.rsplit(".", 1)[0]
DEFAULT_LIBRARY = "/mnt/games-ssd/SteamLibrary"

_cache = None
_status = {}
previews = None


def preferences():
    addon = bpy.context.preferences.addons.get(PACKAGE)
    return addon.preferences if addon else None


def cache_path():
    return pbr.cache_dir() / "catalogue.json"


def cache():
    global _cache
    if _cache is None:
        _cache = catalogue.load(cache_path())
    return _cache


def save_cache():
    if _cache is not None:
        try:
            catalogue.save(cache_path(), _cache)
        except OSError as exc:
            print(f"Apex Studio: could not save the catalogue cache: {exc}")


def status(game, refresh=False):
    if refresh or game not in _status:
        prefs = preferences()
        override = (prefs.ac_path if game == "AC" else prefs.fh6_path) if prefs else ""
        extra = [prefs.library_path] if prefs and prefs.library_path else [DEFAULT_LIBRARY]
        _status[game] = steam.detect(game, extra, bpy.path.abspath(override) if override else "",
                                     validated=game in cache().get("validated", []))
    return _status[game]


def mark_validated(game):
    validated = cache().setdefault("validated", [])
    if game not in validated:
        validated.append(game)
        _status.pop(game, None)
        save_cache()


def thumbnail(path):
    """Icon id for a local preview image, loaded on demand."""
    if not path or previews is None or not Path(path).is_file():
        return 0
    if path not in previews:
        if len(previews) > 200:
            previews.clear()
        previews.load(path, path, "IMAGE")
    return previews[path].icon_id


class ApexPreferences(bpy.types.AddonPreferences):
    bl_idname = PACKAGE

    library_path: bpy.props.StringProperty(
        name="Steam Library", subtype="DIR_PATH",
        description="Extra Steam library to search (the folder that contains steamapps)")
    ac_path: bpy.props.StringProperty(
        name="Assetto Corsa Folder", subtype="DIR_PATH",
        description="Set only if automatic detection fails")
    fh6_path: bpy.props.StringProperty(
        name="Forza Horizon 6 Folder", subtype="DIR_PATH",
        description="Set only if automatic detection fails")
    max_texture: bpy.props.EnumProperty(
        name="Texture Limit", default="2048",
        items=[("1024", "1024 px", "Light on memory"), ("2048", "2048 px", "Balanced"),
               ("4096", "4096 px", "Full resolution where available")])

    characters_path: bpy.props.StringProperty(
        name="Character Folder", subtype="DIR_PATH",
        description="Folder with your own character models (searched with its subfolders, never modified)")
    textures_path: bpy.props.StringProperty(
        name="Character Textures", subtype="DIR_PATH",
        description="Where to look for textures a character file cannot find")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "library_path")
        col.prop(self, "ac_path")
        col.prop(self, "fh6_path")
        col.prop(self, "max_texture")
        col.prop(self, "characters_path")
        col.prop(self, "textures_path")


def register():
    global previews, _cache
    _cache = None
    _status.clear()
    previews = bpy.utils.previews.new()


def unregister():
    global previews
    if previews is not None:
        bpy.utils.previews.remove(previews)
        previews = None
