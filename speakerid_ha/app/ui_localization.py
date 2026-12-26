"""Small shared language setting for UI and HA notifications."""
import json
import logging
import os
from pathlib import Path
from threading import RLock

ROOT = Path(__file__).with_name("ui")
FILE = Path(os.getenv("SPEAKER_UI_LANGUAGE_FILE", "/data/ui_language.json"))
LOCK = RLock()
LOG = logging.getLogger(__name__)


def selected():
    try:
        value = json.loads(FILE.read_text(encoding="utf-8")).get("language")
        return value if value in ("en", "hu") else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        LOG.warning("UI language unavailable")
        return None


def set_language(value):
    if value not in ("en", "hu"):
        raise ValueError("Invalid UI language")
    with LOCK:
        if selected() != value:
            import speakerid_storage
            from training_run import write_json
            speakerid_storage.require_space(4096)
            FILE.parent.mkdir(parents=True, exist_ok=True)
            write_json(FILE, {"language": value})
    return value


def notification_words(language=None):
    value = language or selected() or "hu"  # preserve existing deployments until chosen
    if value not in ("en", "hu"):
        value = "hu"
    return json.loads((ROOT / (value + ".json")).read_text(encoding="utf-8"))["notifications"]
