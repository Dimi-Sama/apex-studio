# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only, case-insensitive access to FH6 `game:\\` paths inside loose files and zips.

Nothing is ever extracted to disk here; members are read into memory.
"""
import zipfile
from pathlib import Path

MAX_MEMBER = 512 * 1024 * 1024  # refuse implausibly large members


class ArchiveError(OSError):
    pass


class GameFiles:
    """`media` is the game's media directory (…/ForzaHorizon6/media)."""

    def __init__(self, media):
        self.media = Path(media)
        self._zips = {}
        self._dirs = {}
        self.unreadable = {}  # archive path -> reason (e.g. still downloading)

    def close(self):
        for z, _ in self._zips.values():
            z.close()
        self._zips.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _entries(self, folder):
        if folder not in self._dirs:
            try:
                self._dirs[folder] = {p.name.lower(): p for p in folder.iterdir()}
            except OSError:
                self._dirs[folder] = {}
        return self._dirs[folder]

    def _zip(self, path):
        if path not in self._zips:
            try:
                z = zipfile.ZipFile(path)
            except (OSError, zipfile.BadZipFile) as exc:
                raise ArchiveError(f"cannot open {path.name}: {exc}") from exc
            self._zips[path] = (z, {i.filename.lower(): i for i in z.infolist()})
        return self._zips[path]

    @staticmethod
    def split(game_path):
        parts = [p for p in game_path.replace("\\", "/").lower().split("/") if p]
        if parts and parts[0] == "game:":
            parts = parts[1:]
        if parts and parts[0] == "media":
            parts = parts[1:]
        if any(p == ".." for p in parts):
            raise ArchiveError(f"unsafe path: {game_path}")
        return parts

    def read(self, game_path):
        """Return the bytes behind a game path, or None when absent."""
        parts = self.split(game_path)
        folder = self.media
        for i, part in enumerate(parts):
            entries = self._entries(folder)
            rest = "/".join(parts[i + 1:])
            hit = entries.get(part)
            if hit is not None and hit.is_file() and i == len(parts) - 1:
                return hit.read_bytes()
            # a "<name>.zip" stands in for the directory "<name>"
            archive = entries.get(part + ".zip")
            if archive is not None and rest and archive not in self.unreadable:
                data = self._member(archive, rest)
                if data is not None:
                    return data
            if hit is None or not hit.is_dir():
                return None
            folder = hit
        return None

    def _member(self, archive, name):
        try:
            z, index = self._zip(archive)
        except ArchiveError as exc:
            self.unreadable[archive] = str(exc)
            return None
        info = index.get(name)
        if info is None:
            return None
        if info.file_size > MAX_MEMBER:
            raise ArchiveError(f"{name} is implausibly large")
        try:
            return z.read(info)
        except (OSError, zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
            self.unreadable[(archive, name)] = f"cannot read {name} from {archive.name}: {exc}"
            return None
