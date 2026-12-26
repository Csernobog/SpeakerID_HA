# Changelog

## 0.2.12-dev5 — installation preview

- First clean, public HA App repository based on the accepted 0.2.12-dev4 UI.
- Native App repository metadata, documentation links and Apache-2.0 source license.
- Removed obsolete single-device startup guard and configuration option; the existing persistent per-satellite allowlist remains authoritative and defaults to deny.
- Removed hard-coded satellite suggestions and redundant MQTT device-name mappings; existing persisted device bindings are preserved by ordinary in-place upgrades.
- Generic synthetic test identifiers; no household recordings, personal profiles or credentials included.
- Labeling remains two columns on wide screens and one on mobile; no new recognition features.

Local static, Python regression and frontend smoke checks passed. Target Supervisor builds, live installation/update/migration and backup/restore remain pending. This is not the 1.0 release.
