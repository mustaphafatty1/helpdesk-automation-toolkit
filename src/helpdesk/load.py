from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from helpdesk.errors import HelpdeskError


def load_json(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise HelpdeskError(
            f"Could not find {path}. Run commands from the repository root."
        ) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise HelpdeskError(f"{path} is not valid JSON: {exc}") from exc
