FROM python:3.11-slim-bookworm

ARG BUILD_VERSION=0.2.12-dev6
ARG BUILD_ARCH=aarch64
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="app" \
      io.hass.arch="${BUILD_ARCH}"

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY app/ /app/
COPY run.py /app/run.py
COPY test_lifespan.py /app/test_lifespan.py
COPY test_device_policy.py /app/test_device_policy.py
COPY test_family_descriptor.py /app/test_family_descriptor.py
COPY test_family_preferences.py /app/test_family_preferences.py
COPY test_context_resolver.py /app/test_context_resolver.py
COPY test_standalone_family.py /app/test_standalone_family.py
COPY test_storage.py /app/test_storage.py
COPY test_revamp_ui.py /app/test_revamp_ui.py
COPY test_ui_localization.py /app/test_ui_localization.py
COPY test_lifecycle.py /app/test_lifecycle.py
COPY test_model_acquisition.py /app/test_model_acquisition.py
COPY test_model_descriptor.py /app/test_model_descriptor.py
COPY test_training_run.py /app/test_training_run.py
COPY test_training_pipeline.py /app/test_training_pipeline.py
COPY test_training_jobs.py /app/test_training_jobs.py
COPY test_mqtt_state.py /app/test_mqtt_state.py
COPY test_candidate_acquisition.py /app/test_candidate_acquisition.py
COPY test_comparison_plan.py /app/test_comparison_plan.py
COPY test_comparison_evaluation.py /app/test_comparison_evaluation.py
COPY test_evaluation_jobs.py /app/test_evaluation_jobs.py
COPY test_bundle_activation.py /app/test_bundle_activation.py
COPY test_activation_control.py /app/test_activation_control.py
COPY test_daily_summary.py /app/test_daily_summary.py

EXPOSE 8124 8099
CMD ["python", "/app/run.py"]

