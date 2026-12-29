"""Self-contained allowlist regression tests for the HA App CI image."""
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch

import device_policy
from collector import sample
from fastapi import HTTPException


class DeniedRequest:
    headers = {"content-type": "application/octet-stream", "x-device-id": "ExampleSatellite"}
    async def body(self):
        raise AssertionError("Denied device must not have its PCM body read")


async def test_reject():
    try:
        await sample(DeniedRequest())
    except HTTPException as error:
        assert error.status_code == 403
    else:
        raise AssertionError("Disabled device accepted")


def test():
    with tempfile.TemporaryDirectory() as folder:
        with patch.object(device_policy, "POLICY_FILE", Path(folder) / "devices.json"):
            device_policy.initialize()
            assert not device_policy.is_allowed("DemoSatellite")
            assert not device_policy.is_allowed("ExampleSatellite")
            assert not device_policy.is_allowed("../bad")
            asyncio.run(test_reject())
            found = [{"entity_id": "assist_satellite.example_satellite", "name": "Kitchen"}]
            device_policy.set_permission("assist_satellite.example_satellite", "ExampleSatellite", True, found)
            assert device_policy.is_allowed("ExampleSatellite")
            assert device_policy.satellite_entity_id("ExampleSatellite") == "assist_satellite.example_satellite"
            assert device_policy.satellite_entity_id("examplesatellite") is None
            assert device_policy.satellite_entity_id("../bad") is None
            assert device_policy.satellite_entity_id("unknown") is None
            data = device_policy._load()
            data["entries"]["Other"] = {"enabled": True, "entity_id": "assist_satellite.example_satellite"}
            device_policy._save(data)
            assert device_policy.satellite_entity_id("ExampleSatellite") is None
            assert device_policy.satellite_entity_id("Other") is None
            del data["entries"]["Other"]
            device_policy._save(data)
            device_policy.set_permission("assist_satellite.example_satellite", "ExampleSatellite", False, found)
            assert not device_policy.is_allowed("ExampleSatellite")
            assert device_policy.satellite_entity_id("ExampleSatellite") is None
            assert not device_policy.is_allowed("DemoSatellite")
            device_policy._save({"version": 1, "entries": {"DemoSatellite": {"enabled": True, "entity_id": None}}})
            device_policy.initialize()
            assert device_policy.is_allowed("DemoSatellite")
            assert device_policy.satellite_entity_id("DemoSatellite") is None
            found.append({"entity_id": "assist_satellite.demosatellite", "name": "DemoSatellite"})
            device_policy.set_permission("assist_satellite.demosatellite", "DemoSatellite", True, found)
            assert device_policy.satellite_entity_id("DemoSatellite") == "assist_satellite.demosatellite"
            try:
                device_policy.set_permission("assist_satellite.fake", "Evil", True, found)
            except ValueError:
                pass
            else:
                raise AssertionError("Unknown satellite permission accepted")
            device_policy.POLICY_FILE.write_text("invalid json")
            assert device_policy.satellite_entity_id("DemoSatellite") is None
    print("SATELLITE POLICY AND EARLY REJECT PASS")


if __name__ == "__main__":
    test()
