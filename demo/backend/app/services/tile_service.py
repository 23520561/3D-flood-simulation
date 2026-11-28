"""Service to manage OGC 3D Tiles lifecycle and asynchronous generation."""
from __future__ import annotations
import logging
import threading
from pathlib import Path
from app.core.config import settings

log = logging.getLogger("uvicorn.error")

_generation_lock = threading.Lock()
_is_generating = False


class TileService:
    def __init__(self, tiles_dir: Path | None = None):
        self.tiles_dir = tiles_dir or settings.buildings_tiles_dir
        self.tileset_file = self.tiles_dir / "tileset.json"

    def has_tileset(self) -> bool:
        """Returns True if tileset.json exists."""
        return self.tileset_file.exists()

    def get_tileset_url(self) -> str | None:
        """Returns public URL with mtime cache-buster for Cesium/Three.js if tileset is generated."""
        if self.has_tileset():
            mtime = int(self.tileset_file.stat().st_mtime)
            return f"/tiles/buildings/tileset.json?v={mtime}"
        return None

    def get_status(self) -> dict[str, str | bool]:
        global _is_generating
        return {
            "exists": self.has_tileset(),
            "generating": _is_generating,
            "status": "generating" if _is_generating else ("ready" if self.has_tileset() else "missing"),
            "tileset_url": self.get_tileset_url() or "",
        }

    def generate_tiles_task(self) -> bool:
        """Executes 3D tiles generation in background or worker task."""
        global _is_generating
        if not _generation_lock.acquire(blocking=False):
            log.info("Tile generation is already in progress.")
            return False

        _is_generating = True
        try:
            from app.tiler import generate_3d_tiles
            log.info("Starting OGC 3D Tiles generation...")
            generate_3d_tiles()
            log.info("OGC 3D Tiles generated successfully at %s", self.tiles_dir)
            return True
        except Exception as e:
            log.warning("Could not generate 3D tiles: %s", e)
            return False
        finally:
            _is_generating = False
            _generation_lock.release()

