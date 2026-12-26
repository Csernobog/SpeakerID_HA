"""Inventory with no symlink traversal; immutable file identity for rechecks."""
from dataclasses import dataclass
from pathlib import Path
import os
import stat


@dataclass(frozen=True)
class Item:
    name: str
    size: int
    inode: int
    device: int
    mtime_ns: int
    ctime_ns: int


def inspect(root, name):
    root, rel = Path(root), Path(name)
    if root.is_symlink() or rel.is_absolute() or '..' in rel.parts or not rel.parts:
        raise ValueError("Unsafe inventory path")
    path = root
    for part in rel.parts:
        path = path / part
        s = path.lstat()
        if stat.S_ISLNK(s.st_mode):
            raise ValueError("Symlink in inventory path")
    if not stat.S_ISREG(s.st_mode):
        raise ValueError("Not a regular file")
    return Item(rel.as_posix(), s.st_size, s.st_ino, s.st_dev, s.st_mtime_ns, s.st_ctime_ns)


def inventory(root, suffix=None):
    root = Path(root)
    if root.is_symlink():
        raise ValueError("Inventory root is a symlink")
    if not root.exists():
        return []
    result = []
    def fail(error):
        raise error
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=fail):
        dirs[:] = [n for n in dirs if not (Path(folder) / n).is_symlink()]
        for n in names:
            path = Path(folder) / n
            if path.is_symlink() or (suffix and path.suffix.lower() != suffix):
                continue
            try:
                result.append(inspect(root, path.relative_to(root).as_posix()))
            except FileNotFoundError:
                continue
    return sorted(result, key=lambda x: x.name)
