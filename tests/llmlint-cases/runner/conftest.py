"""Put the create-repo skill's isolated llmlint host on the import path."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "skills" / "bootstrap" / "create-repo" / "tests"))
