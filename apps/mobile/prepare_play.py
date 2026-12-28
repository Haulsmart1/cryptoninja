"""Prepare an isolated Android release project from a reviewed paper-only origin."""

from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "device"))

from prepare_connected import prepare  # noqa: E402

PACKAGE = "app.cryptoninja.android"


if __name__ == "__main__":
    try:
        origin = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("PAPER_QA_ORIGIN")
        prepare("android", Path(sys.argv[1]), origin)
    except (ValueError, FileExistsError, IndexError) as error:
        sys.exit(str(error) if str(error) else "Usage: prepare_play.py <destination> [PAPER_QA_ORIGIN]")
