"""Non-coercive daily summary based on the active profile and capture timestamps."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

NOTIFICATION_ID = "liora_speakerid_daily_status"
ADVICE = "Az új minták címkézése és bevonása a tanításba javíthatja a beszélőfelismerés pontosságát."


def utc_time(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def captured_at(name):
    match = re.match(r"^(\d{8}T\d{6}_\d{6}Z)_", Path(name).name)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%dT%H%M%S_%fZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def inventory_since(files, profile_created_at):
    """Use acquisition time encoded by the collector, never filesystem mtime."""
    cutoff = utc_time(profile_created_at)
    new = unknown = 0
    for name in files:
        stamp = captured_at(name)
        if stamp is None:
            unknown += 1
        elif cutoff is not None and stamp > cutoff:
            new += 1
    return {"new_since_training": new if cutoff is not None else None,
            "unknown_capture_time": unknown}


def message(snapshot, language="hu"):
    from ui_localization import notification_words
    text = notification_words(language)
    s = snapshot["samples"]
    r = snapshot["recognition"]
    lines = [text["total"].format(total=s["total"]),
             text["labeled"].format(labeled=s["labeled"], unlabeled=s["unlabeled"])]
    count = r.get("trained_sample_count")
    if type(count) is int and count >= 0:
        lines.append(text["trained"].format(count=count))
    new = s.get("new_since_training")
    lines.append(text["new"].format(new=str(new) if new is not None else text["undetermined"]))
    if s.get("unknown_capture_time"):
        lines.append(text["unknown"].format(count=s["unknown_capture_time"]))
    return "\n".join(lines) + "\n\n" + text["advice"]


def step(previous, enabled, now, inventory, notify, language="hu"):
    """Return updated state only after a successful HA notification operation.

    inventory is lazy: no sample/label scan between successful daily updates.
    notify(action, body) must raise on failed delivery.
    """
    state = dict(previous)
    if not enabled:
        if state.get("visible") is True:
            notify("dismiss", {"notification_id": NOTIFICATION_ID})
            state["visible"] = False
        return state
    last = utc_time(state.get("last_sent_at"))
    if last is not None and now - last < timedelta(hours=24) and state.get("language", "hu") == language:
        return state
    from ui_localization import notification_words
    body = {"notification_id": NOTIFICATION_ID, "title": notification_words(language)["dailyTitle"],
            "message": message(inventory(), language)}
    notify("create", body)
    state.update(last_sent_at=now.astimezone(timezone.utc).isoformat(), visible=True, language=language)
    return state
