"""Writes docs/settings.example.yaml again after a setting was added or changed."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components" / "battery_planner"))
from core.config_file import dump  # noqa: E402

(ROOT / "docs" / "settings.example.yaml").write_text(dump({}), encoding="utf-8")
