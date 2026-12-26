"""Preview/revision and exact-file deletion. Policy and locking are caller-owned."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from .inventory import inspect


def revision(items, policy):
    raw = json.dumps([policy, [asdict(item) for item in items]], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def remove(root, items, permitted):
    removed, skipped, errors, freed = 0, 0, 0, 0
    for item in items:
        try:
            if not permitted(item) or inspect(root, item.name) != item:
                skipped += 1
                continue
            (Path(root) / item.name).unlink()
            removed += 1
            freed += item.size
        except (FileNotFoundError, ValueError):
            skipped += 1
        except OSError:
            errors += 1
    return {"removed": removed, "skipped": skipped, "errors": errors, "freed_bytes": freed}
