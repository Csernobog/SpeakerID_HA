#!/usr/bin/env python3
"""Home Assistant app entrypoint: read Supervisor options before importing the service."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOG = logging.getLogger("liora.speakerid.addon")

DATA = Path("/data")
CONFIG = Path("/config")
MODEL_NAME = "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"


def main():
    options = json.loads((DATA / "options.json").read_text(encoding="utf-8"))

    samples = DATA / "samples"
    model_dir = DATA / "models"
    samples.joinpath("pending").mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    bundled_model = model_dir / MODEL_NAME
    # An exact, operator-supplied model can accompany the private profiles.
    # This takes priority over cached/downloaded model revisions.
    trusted_model = CONFIG / MODEL_NAME
    profiles = CONFIG / "profiles.json"

    # Recognition is optional. Engine verifies the exact model/profile pair.
    # Do not perform network downloads before the HTTP listeners start.
    model = trusted_model if trusted_model.is_file() else bundled_model
    if not model.is_file():
        LOG.warning("CAMPPlus model not installed; collection-only mode")
    if not profiles.is_file():
        LOG.info("No trained profiles; collection-only mode")

    # Compatibility names retain the existing unmodified collector/trainer behavior.
    env = {
        "MWW_SAMPLE_DIR": str(samples),
        "MWW_ENABLE_TRAINING": "0",
        "SPEAKER_STORAGE_ENABLED": "1",
        "SPEAKER_WAV_QUOTA_MB": str(options.get("wav_quota_mb", 1024)),
        "SPEAKER_FREE_RESERVE_MB": str(options.get("free_reserve_mb", 1024)),
        "SPEAKER_RETENTION_DAYS": str(options.get("unlabeled_retention_days", 30)),
        "SPEAKER_AUTO_CLEANUP": "1" if options.get("auto_cleanup", False) else "0",
        "SPEAKER_STATUS_FILE": str(DATA / "status" / "last_recognition.json"),
        "MWW_TRAINING_SAMPLE_DIR": str(samples / "pending"),
        "MWW_LABEL_FILE": str(samples / "labels.json"),
        "SPEAKER_SAMPLE_DIR": str(samples / "pending"),
        "SPEAKER_PROFILES": str(profiles),
        "SPEAKER_MODEL": str(model),
        "SPEAKER_MODEL_DESCRIPTOR": str(DATA / "model_descriptor.json"),
        "SPEAKER_SERVICE_URL": "http://127.0.0.1:8124/identify",
        "SPEAKER_THREADS": "1",
        "SPEAKER_AUTO_DOWNLOAD": "1" if options.get("auto_download_model", True) else "0",
        "SPEAKER_DAILY_SUMMARY": "1" if options.get("daily_summary", True) else "0",
        "SPEAKER_SAMPLE_GOAL": str(max(1, int(options.get("sample_goal", 30)))),
        "SPEAKER_PERSON_GOAL": str(max(3, int(options.get("person_goal", 10)))),
        "SPEAKER_THRESHOLD": str(options.get("threshold", 0.65)),
        "SPEAKER_MARGIN": str(options.get("margin", 0.05)),
        "SPEAKER_MQTT_HOST": str(options.get("mqtt_host", "")),
        "SPEAKER_MQTT_PORT": str(options.get("mqtt_port", 1883)),
        "SPEAKER_MQTT_USER": str(options.get("mqtt_user", "")),
        "SPEAKER_MQTT_PASSWORD": str(options.get("mqtt_password", "")),
        "SPEAKER_MQTT_PREFIX": str(options.get("mqtt_prefix", "speakerid_ha")),
        "SPEAKER_INSTANCE_ID": "ha",
    }
    os.environ.update(env)
    # Bootstrap the persistent allowlist before either HTTP listener accepts samples.
    from device_policy import initialize
    initialize()
    import family_descriptor
    family_descriptor.initialize(profiles, samples / "labels.json")
    LOG.info("Starting HA SpeakerID, prefix=%s, model=%s", env["SPEAKER_MQTT_PREFIX"], model.name)
    asyncio.run(serve_apps())


async def serve_apps():
    import signal
    from contextlib import contextmanager
    import uvicorn

    class ManagedServer(uvicorn.Server):
        # Support both older and newer Uvicorn signal APIs.
        def install_signal_handlers(self):
            pass

        @contextmanager
        def capture_signals(self):
            yield

    configs = [
        uvicorn.Config("addon_app:app", host="0.0.0.0", port=8124, workers=1,
                       log_level="info", timeout_graceful_shutdown=8),
        uvicorn.Config("web_app:app", host="0.0.0.0", port=8099, workers=1,
                       log_level="info", timeout_graceful_shutdown=8),
    ]
    servers = [ManagedServer(config) for config in configs]
    await supervise_servers(servers, signal)


async def supervise_servers(servers, signal_module, shutdown_timeout=12):
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    signals = (signal_module.SIGTERM, signal_module.SIGINT)
    installed = []
    tasks = []
    waiter = None

    def request_stop():
        stop.set()
        for server in servers:
            server.should_exit = True

    async def serve_one(server):
        try:
            await server.serve()
        except SystemExit as exc:
            # Uvicorn may call sys.exit on bind/startup failure.
            raise RuntimeError("Uvicorn exited during startup") from exc

    try:
        for sig in signals:
            loop.add_signal_handler(sig, request_stop)
            installed.append(sig)
        tasks = [asyncio.create_task(serve_one(server)) for server in servers]
        waiter = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait([*tasks, waiter], return_when=asyncio.FIRST_COMPLETED)
        unexpected = not stop.is_set()
        LOG.info("SpeakerID shutdown: %s", "unexpected listener exit" if unexpected else "requested")
        for server in servers:
            server.should_exit = True
        _, pending = await asyncio.wait(tasks, timeout=shutdown_timeout)
        if pending:
            LOG.error("SpeakerID graceful shutdown timed out")
            for task in pending:
                task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise RuntimeError("SpeakerID listener failed during operation or shutdown") from result
        if unexpected:
            raise RuntimeError("SpeakerID listener stopped unexpectedly")
        LOG.info("SpeakerID graceful shutdown complete")
    finally:
        if waiter is not None:
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        for sig in installed:
            loop.remove_signal_handler(sig)


if __name__ == "__main__":
    main()

