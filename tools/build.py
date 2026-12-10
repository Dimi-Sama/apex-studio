#!/usr/bin/env python3
"""Build dist/apex_studio-<version>.zip and refuse to ship game files."""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = (".kn5", ".modelbin", ".swatchbin", ".materialbin", ".carbin", ".dds", ".png", ".jpg", ".zip",
             ".blend", ".acd", ".apxrec", ".wav", ".mp4", ".ogg", ".flac", ".bank")


def main():
    shutil.copy(ROOT / "LICENSE", ROOT / "apex_studio" / "LICENSE.txt")
    shutil.copy(ROOT / "THIRD_PARTY_NOTICES.md", ROOT / "apex_studio" / "THIRD_PARTY_NOTICES.md")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    subprocess.run(["blender", "--command", "extension", "build", "--source-dir", str(ROOT / "apex_studio"),
                    "--output-dir", str(dist)], check=True)
    archive = max(dist.glob("apex_studio-*.zip"), key=lambda p: p.stat().st_mtime)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
    bad = [n for n in names if n.lower().endswith(FORBIDDEN) or "__pycache__" in n]
    if bad or "blender_manifest.toml" not in names:
        sys.exit(f"refusing package: {bad or 'manifest missing'}")
    subprocess.run(["blender", "--command", "extension", "validate", str(archive)], check=True)
    print(f"OK {archive} ({len(names)} files, {archive.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
