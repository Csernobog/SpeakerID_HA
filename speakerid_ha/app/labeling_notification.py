"""Setup labeling reminder and low-frequency advisory for trained systems."""
import asyncio
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from urllib.request import Request, urlopen

import daily_summary
import ui_localization
import lifecycle
import speaker_service
from training_run import write_json

LOG = logging.getLogger(__name__)
STATE = Path("/data/status/labeling_notification.json")
DAILY_STATE = Path("/data/status/daily_summary.json")
NOTIFICATION_ID = "liora_speakerid_labeling"


def _read_state(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid notification state")
    return data


def _save_state(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, data)


def _send(token, action, body):
    request = Request("http://supervisor/core/api/services/persistent_notification/" + action,
                      data=json.dumps(body).encode(), method="POST",
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        response.read()


def check():
    token = os.getenv("SUPERVISOR_TOKEN")
    if not token:
        return
    language = ui_localization.selected() or "hu"
    words = ui_localization.notification_words(language)
    recognition = speaker_service.health()
    ready = recognition["recognition_ready"]
    # Preserve the accepted setup reminder behavior; once recognition works,
    # dismiss the setup reminder without calculating the entire inventory.
    try:
        due = False if ready else lifecycle.snapshot(recognition)["training"]["labeling_due"]
        previous = _read_state(STATE)
        if previous.get("due", False) != due or (due and previous.get("language", "hu") != language):
            body = {"notification_id": NOTIFICATION_ID}
            if due:
                body.update(title=words["labelTitle"], message=words["labelMessage"])
            _send(token, "create" if due else "dismiss", body)
            _save_state(STATE, {"due": due, "language": language})
    except Exception as exc:
        LOG.warning("Labeling reminder unavailable: %s", exc)
    try:
        previous = _read_state(DAILY_STATE)
        updated = daily_summary.step(
            previous, ready and os.getenv("SPEAKER_DAILY_SUMMARY", "1") == "1",
            datetime.now(timezone.utc),
            lambda: lifecycle.snapshot(recognition),
            lambda action, body: _send(token, action, body), language=language)
        if updated != previous:
            _save_state(DAILY_STATE, updated)
    except Exception as exc:
        LOG.warning("Daily summary unavailable: %s", exc)


async def monitor():
    while True:
        try:
            await asyncio.to_thread(check)
        except Exception as exc:
            LOG.warning("Notification check unavailable: %s", exc)
        await asyncio.sleep(300)
