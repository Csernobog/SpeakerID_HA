"""Four-state capacity guard with independent hard floor and hysteresis."""
from dataclasses import dataclass
from enum import IntEnum
import shutil

MIB = 1024 * 1024


class State(IntEnum):
    NORMAL = 0
    WARNING = 1
    PROTECTED = 2
    CRITICAL = 3


@dataclass(frozen=True)
class Limits:
    quota: int
    reserve: int
    critical: int = 256 * MIB
    hysteresis: int = 64 * MIB

    def __post_init__(self):
        if not (self.quota > 0 and self.reserve >= 512 * MIB and
                0 < self.critical < self.reserve and self.hysteresis > 0):
            raise ValueError("Invalid storage limits")


class Guard:
    def __init__(self, limits):
        self.limits = limits
        self.state = State.NORMAL

    def assess(self, used, free, incoming=0):
        l = self.limits
        remaining, projected = free - incoming, used + incoming
        if remaining <= l.critical:
            target = State.CRITICAL
        elif remaining <= l.reserve or projected > l.quota:
            target = State.PROTECTED
        elif remaining <= l.reserve + l.reserve or projected >= l.quota * .8:
            target = State.WARNING
        else:
            target = State.NORMAL
        # A worsening condition applies immediately. Recovery needs headroom.
        if target < self.state:
            h = l.hysteresis
            if self.state == State.CRITICAL and remaining <= l.critical + h:
                target = State.CRITICAL
            elif self.state >= State.PROTECTED and target < State.PROTECTED and (
                    remaining <= l.reserve + h or projected > l.quota - min(h, l.quota // 20)):
                target = State.PROTECTED
            elif self.state >= State.WARNING and target == State.NORMAL and (
                    remaining <= 2 * l.reserve + h or projected >= l.quota * .75):
                target = State.WARNING
        self.state = target
        return target

    def check(self, path, used, incoming=0):
        return self.assess(used, shutil.disk_usage(path).free, incoming)
