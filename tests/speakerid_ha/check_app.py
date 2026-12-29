#!/usr/bin/env python3
"""Static preflight; does not claim that the HAOS App has run on ARM64."""
import ast
import re
from pathlib import Path
import sys
import yaml

tests = Path(__file__).resolve().parent
root = tests.parents[1] / "speakerid_ha"
config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
version = re.search(r"^ARG BUILD_VERSION=(\S+)$", dockerfile, re.MULTILINE)
assert version and version.group(1) == config["version"], "HA config/image version mismatch"
regressions = sorted(tests.glob("test_*.py"))
assert regressions, "No regression scripts found"
assert not list(root.rglob("test_*.py")), "Regression scripts must stay outside the App build context"
assert not list(root.rglob("test_*.js")), "Frontend tests must stay outside the App build context"
assert not (root / "check_app.py").exists(), "Preflight script must stay outside the App build context"
copy_lines = [line.strip() for line in dockerfile.splitlines() if re.match(r"^\s*COPY\s", line)]
assert copy_lines == ["COPY requirements.txt /app/requirements.txt", "COPY app/ /app/", "COPY run.py /app/run.py"], "Unexpected files copied into runtime image"
for test in regressions:
    ast.parse(test.read_text(encoding="utf-8"), filename=str(test))
assert config["ingress"] is True
assert config["ingress_port"] == 8099
assert config["ports"]["8124/tcp"] == 1824
assert config["map"][0]["type"] == "app_config"
assert "allowed_device" not in config["options"]
assert set(config["arch"]) == {"aarch64", "amd64"}
assert config["options"]["mqtt_prefix"] == "speakerid_ha"

for path in list((root / "app").rglob("*.py")) + [root / "run.py"]:
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    print("SYNTAX PASS", path.relative_to(root))

lan = (root / "app" / "addon_app.py").read_text(encoding="utf-8")
ingress = (root / "app" / "web_app.py").read_text(encoding="utf-8")
ui = (root / "app" / "training.html").read_text(encoding="utf-8")
assert 'path == "/api/speaker/sample"' in lan
assert 'request.client.host in ("127.0.0.1", "::1")' in lan
assert 'SUPERVISOR_PROXY = "172.30.32.2"' in ingress
assert 'app.include_router(training_router)' in ingress
assert "const appBase=new URL" in ui
assert "const endpoint=new URL('api/training',appBase)" in ui
print("PACKAGING PASS:", config["version"], len(regressions), "regression scripts outside App build context")
print("LAYOUT PASS: isolated ESP collector and Ingress management")
print("NOTE: HAOS runtime, native ARM64 image, real model, MQTT and performance are NOT validated.")

