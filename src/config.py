from __future__ import annotations

from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

IST = ZoneInfo("Asia/Kolkata")
ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
ARCHIVE_DIR = DOCS_DIR / "archive"
SEEN_PATH = DATA_DIR / "seen.json"

SECTION_NAMES = {
    "B": "International",
    "C": "India National",
    "D": "Tamil Nadu",
    "E": "Financial & Business",
    "F": "Discoveries, Tech, Science, Sports & Health",
}

SECTION_QUOTAS = {
    "A": 5,
    "B": 10,
    "C": 10,
    "D": 10,
    "E": 10,
    "F": 15,
}


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_sources_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "sources.yaml")


def load_llm_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "llm.yaml")


def load_calendar_config() -> dict[str, Any]:
    cal_path = CONFIG_DIR / "calendar.yaml"
    if not cal_path.exists():
        return {"events": []}
    return load_yaml(cal_path)


def load_prompt(name: str) -> str:
    return (CONFIG_DIR / "prompts" / f"{name}.md").read_text(encoding="utf-8").strip()