#!/usr/bin/env python3
"""Turn the raw screenshots into the tutorial pictures (needs ImageMagick).

    python3 tools/doc_images.py RAW_DIR [RENDER_DIR]

Panels are cut out of the 1920x1080 window and get numbered markers that match
the lists in TUTO_Apex_Studio.md. The pictures show game assets: docs/images is
ignored by git and never goes into the extension ZIP.
"""
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "images"
SIDEBAR = "310x890+1262+88"
PAD = 46

# picture name: heights of the numbered markers, in sidebar pixels
PANELS = {
    "03_garage_ac": (78, 111, 176, 270, 426, 482, 513),
    "04_garage_fh6": (),
    "05_paint_shop": (78, 106, 162, 228, 293, 461),
    "06_style_lab": (78, 106, 134),
    "07_rig": (78, 143, 437, 664, 734),
    "08_gearbox": (115, 179, 275, 345, 409, 511, 741),
    "10_seating": (87, 119, 296, 366, 532, 560, 685, 741),
    "11_corrections": (504, 590, 685, 713),
    "11b_driving_animation": (504, 560, 625, 773, 801),
    "12_world_browser": (50, 78, 106, 134, 356, 384, 412, 445, 678),
    "13_imported_track": (690, 770, 802, 867),
    "14_import_options": (),
    "15_sky_and_style": (620, 652, 684, 716, 748, 818),
    "15b_lamps_and_style": (370, 498, 664, 728, 766, 798, 862),
    "16_path_and_events": (81, 112, 140, 180, 240, 305, 356, 384, 417),
    "18_ai_line": (615, 643, 671, 699, 732, 764, 796, 828, 860),
    "20_lights": (78, 190, 340, 580, 707, 735),
    "21_vfx": (106, 139, 220, 670, 712),
    "22_sound_lab": (148, 281, 440, 660, 759),
    "23_cameras": (78, 106, 200, 299, 465),
    "27_diagnostics": (),
}
WINDOWS = ("01_preferences", "02_overview", "13_imported_track", "25_manual_edit", "25b_dope_sheet", "26_render")
RENDERS = {"A_track_import": "r_track", "B_road_following": "r_mountain", "C_ai_racing_line": "r_drift",
           "D_night_driving": "r_night", "E_braking_reverse": "r_brake", "F_anime": "r_anime",
           "H_complete_workflow": "r_workflow"}


def magick(*args):
    subprocess.run(["magick", *map(str, args)], check=True)


def panel(raw, name, marks):
    args = [raw / f"{name}.png", "-crop", SIDEBAR, "+repage", "-background", "#1d1d1d", "-gravity", "east",
            "-extent", f"{310 + PAD}x890", "-gravity", "northwest"]
    for number, y in enumerate(marks, 1):
        args += ["-fill", "none", "-stroke", "#ff4d4d", "-strokewidth", "3",
                 "-draw", f"line 34,{y} {PAD + 10},{y}",
                 "-fill", "#e0262c", "-stroke", "white", "-strokewidth", "2",
                 "-draw", f"circle 20,{y} 20,{y - 14}",
                 "-fill", "white", "-stroke", "none", "-pointsize", "18",
                 "-annotate", f"+{15 if number < 10 else 10}+{y - 11}", str(number)]
    magick(*args, "-strip", OUT / f"p_{name}.png")


def main():
    raw = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for name, marks in PANELS.items():
        panel(raw, name, marks)
    for name in WINDOWS:
        args = [raw / f"{name}.png"]
        if name == "02_overview":  # point at the Apex Studio tab
            args += ["-fill", "none", "-stroke", "#ff4d4d", "-strokewidth", "5",
                     "-draw", "ellipse 1561,375 22,60 0,360", "-draw", "line 1420,560 1545,420",
                     "-draw", "line 1545,420 1515,432", "-draw", "line 1545,420 1540,452"]
        magick(*args, "-resize", "1280x", "-strip", "-quality", "86", OUT / f"w_{name}.jpg")
    if len(sys.argv) > 2:
        for source, name in RENDERS.items():
            stills = sorted(Path(sys.argv[2]).glob(f"{source}_?.png"))
            if stills:
                magick(stills[len(stills) // 2 if source != "E_braking_reverse" else 0], "-strip",
                       "-quality", "88", OUT / f"{name}.jpg")
    print(f"{len(list(OUT.iterdir()))} pictures in {OUT}")


if __name__ == "__main__":
    main()
