# LIORA SpeakerID – User guide (preview)

![LIORA SpeakerID – personalized voice assistant, illustrative example](../assets/speakerid-header.webp)

## Architecture and prerequisites
SpeakerID answers "who spoke?", not "what was said?". A compatible ESPHome satellite sends a short wake-word PCM clip in parallel with the usual Assist pipeline. The App stores WAVs, extracts local CAMPPlus embeddings, compares trained profiles and publishes recognition/context to HA via MQTT. No external LLM is required. Stock satellites do not transmit this sample.

![SpeakerID and Assist parallel processing diagram](../assets/speakerid-pipeline-en.webp)

*Illustration of the parallel processing paths. SpeakerID analyzes the short wake-word sample; Assist STT transcribes the request audio, while intent interpretation happens downstream. SpeakerID does not block Assist, and its result may arrive later or be UNKNOWN.*

Requires HAOS or another Supervisor-managed Apps environment, an MQTT broker and HA MQTT integration for discovery, plus compatible firmware. See [component status](../../esphome/COMPATIBILITY.md). The app declares ARM64 and AMD64; the clean repository install is still under test. 

## Install and configure
[Add repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA) or add `https://github.com/Csernobog/SpeakerID_HA` in Settings → Apps → Install app → Repositories. Locate LIORA SpeakerID and install. The Supervisor builds locally. Use an isolated test system first. Configure MQTT and start; open the Ingress web UI. The host collector port defaults to 1824, mapped to container port 8124; the management UI is Ingress-only on port 8099. Do not forward the collector to the internet: its device allowlist is not cryptographic authentication.

Devices lists discovered Assist Satellite entities, not firmware capabilities. Enter the exact capture ID and enable the satellite; all new installations deny capture by default. Use IDs such as `studysat` or `study-sat` (avoid underscores in this version because filename parsing splits at underscores).
The capture POST uses `http://<HA-IP>:1824/api/speaker/sample`, `application/octet-stream`, mono 16 kHz PCM16, max 160000 bytes (5 seconds), required X-Device-ID and optional X-Wake-Word. HTTP 200 confirms receipt, not identity. HTTP 403 denies unapproved devices. HTTP 507 means critical storage.

## Interface
The persistent header shows lifecycle, App Health, model, MQTT, More Info and latest recognition/score. The UI supports EN/HU, with HA light/dark theme fallback. Save changes before switching languages.
- Family/Person: create a stable ID (e.g. PERSON_A), display name and aliases. UNKNOWN and FALSE_TRIGGER are reserved. Deleting a referenced person is blocked.
- Preferences: create definitions with stable keys. Entity (optional domain), area, or arbitrary single-line nonempty string (up to 2048 characters).
- Family/Mapping: assign a value to a person; disconnect removes the assignment, not the definition. Publish controls HA/MQTT publication; Family sharing is metadata for future features, not a permission grant.
- Devices: configure capture bindings and permissions.
- Model/Labeling, Train, Compare, Setup: collect, label, train, compare, acquire, activate or roll back models.
- Services: standalone Family Descriptor, sample export, cleanup and storage protection.

Lifecycle: SETUP_REQUIRED (no enabled satellite), COLLECTING (enabled device, no person), MAPPING_AVAILABLE (person but no working profile), FULL_CONTEXT (enabled device, registered persons, working recognition). MQTT availability is separate.

## Training and recognition
Use samples from normal speech and varied conditions. Review each recording and assign a person ID; UNKNOWN and FALSE_TRIGGER are not positive training samples. Defaults: 30 total samples and 10 per person, technical minimum 3 valid samples per person. Meeting the minimum is not proof of quality.

Model/Setup downloads a known hash-checked CAMPPlus model if needed. Train makes candidate profiles, not an automatic replacement. For comparison, create one split plan and use it for both training runs; compare held-out known-speaker samples and export CSV. Correct labels and rebuild the plan if necessary. Activate a matching model/profile pair explicitly; roll back if quality declines. Score is a similarity score, margin is the top-two difference; defaults 0.65 and 0.05. Neither is authentication or a calibrated probability. Known-person tests do not establish an unknown-speaker false-accept rate.

## HA cookbook
A discovered sensor receives speaker_id, best_candidate, score, margin, calibrated, last_speak, sample_id, device, processing_ms, sample_retained, assist_satellite_entity_id, display_name and published preferences when available. Sensor IDs are assigned by HA. Use the exact source satellite binding and verify freshness. Recognition is asynchronous: if needed, wait conditionally for a newer result with a bounded timeout. Do not assume a recent result belongs to this utterance. UNKNOWN has no person context. A missing, ambiguous or stale result must fall back neutrally.

[Calendar automation example](../../speakerid_ha/examples/automation_calendar.yaml) uses a person-specific calendar_entity preference and a non-sensitive test calendar. Customize conversation sentences/timing; do not grant access based on voice.

For standalone preferences: enable Services / Standalone HA access and the desired preference's Publish toggle. Find the Family Descriptor sensor (example name below); the persons attribute exposes only published values.
```jinja
{% set entity = 'sensor.speakerid_ha_family_descriptor' %}
{% set persons = (state_attr(entity, 'persons') or {}) if is_state(entity, 'ready') else {} %}
{{ persons.get('PERSON_A', {}).get('favorite_radio', '') }}
```
States ready, disabled or error; the snapshot is non-retained, refreshes periodically and expires after 60s. Disabling does not erase HA history or turn off per-satellite context. Never publish secrets.

## Storage and backup
NORMAL: collection; WARNING: approaching quota/reserve; PROTECTED: no retained WAV, temporary recognition if available; CRITICAL: reject new capture (507). Defaults are quota 1024 MiB, reserve 1024 MiB, unlabeled retention 30 days, auto-cleanup off. Preview and confirm cleanup; only eligible expired unlabeled samples not referenced by training can be deleted. Export contains WAVs/labels/hash manifest, not complete app state. Use an app-inclusive HA backup; /data, app configuration, profiles, model and metadata all matter. Repository migration is separate from same-repository update; keep the local app backed up and stopped when testing conflicting ports or MQTT client IDs.

## Troubleshooting and privacy
No sample: check firmware, exact capture ID, URL/port, permissions, health and logs; 403 disabled, 415 unsupported content type, 400 invalid PCM, 507 storage. UNKNOWN: check sample quality, model/profile hash, and threshold/margin. Missing sensor: broker/credentials, HA MQTT Discovery, recognition event. Missing preference: person/definition/assignment, Publish, fresh recognition.

Voice audio and embeddings are sensitive. Collect only with informed consent, keep data and exports private, do not upload them to issues, and do not expose collector or management ports. Never rely on voice identity alone for access to sensitive information, purchases, locks or alarms. Report reproducible defects with versions, architecture, expected/actual behavior and anonymized logs.

[Release test status](../RELEASE-TEST.md) · [HU](../hu/README.md)
