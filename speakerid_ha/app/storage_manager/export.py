"""Bounded, uncompressed ZIP export with verified file identities and hashes."""
import hashlib
import json
from pathlib import Path
import zipfile
from .inventory import inspect


def export_zip(destination, root, items, metadata, ensure_space, file_id=None):
    records = []
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as archive:
        for item in items:
            if inspect(root, item.name) != item:
                raise ValueError("Dataset changed during export")
            digest = hashlib.sha256()
            with (Path(root) / item.name).open("rb") as source, archive.open("pending/" + item.name, "w") as out:
                while chunk := source.read(65536):
                    ensure_space(len(chunk))
                    digest.update(chunk)
                    out.write(chunk)
            if inspect(root, item.name) != item:
                raise ValueError("Dataset changed during export")
            record = {"name": item.name, "size": item.size, "sha256": digest.hexdigest()}
            if file_id is not None:
                record["sample_id"] = file_id(item.name)
            records.append(record)
        for name, value in metadata.items():
            raw = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
            ensure_space(len(raw))
            archive.writestr(name, raw)
        raw = json.dumps({"schema_version": 1, "files": records}, indent=2).encode()
        ensure_space(len(raw))
        archive.writestr("manifest.json", raw)
