"""Write the OpenAPI document to docs/openapi.json.   python scripts/export_openapi.py"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("EMBEDDING_PROVIDER", "hashing")

from app.main import create_app  # noqa: E402

spec = create_app(start_worker=False).openapi()
(ROOT / "docs" / "openapi.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
print(f"wrote docs/openapi.json ({len(spec['paths'])} paths)")
