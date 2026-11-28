"""CLI command to pre-generate OGC 3D Tiles offline for building streaming."""
from __future__ import annotations
import sys
import time
from pathlib import Path

# Ensure project root is in sys.path
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.tiler import generate_3d_tiles


def main():
    print(f"=== OGC 3D Tiles Generation Tool ===")
    print(f"Target Output Directory: {settings.buildings_tiles_dir}")
    start = time.perf_counter()
    try:
        generate_3d_tiles()
        elapsed = time.perf_counter() - start
        print(f"Tiles generated successfully in {elapsed:.2f}s.")
        tileset = settings.buildings_tiles_dir / "tileset.json"
        if tileset.exists():
            print(f"tileset.json verified ({tileset.stat().st_size} bytes)")
    except Exception as e:
        print(f"Error during tile generation: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

