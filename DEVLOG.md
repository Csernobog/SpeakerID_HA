# Development log — pre-1.0

Archived development changelog. Public release history starts at 1.0 in [the HA App changelog](speakerid_ha/CHANGELOG.md).

## 1.0 — clean-install acceptance build

Promoted the accepted 0.99 App to 1.0 for final clean-install and sample migration/training validation. Synchronized the manifest, Docker build version, frontend cache key and App setup version label. No functional code, configuration schema or ESPHome component changes. Final live operator acceptance completed; approved for the initial public 1.0 release on 2026-12-29.

- Clean installation walkthrough: clarified repository selection, saving configuration before starting the App, and recommended sidebar and Watchdog settings in both language guides and installation documentation.

- Final acceptance progress: clean 1.0 installation and MQTT connection confirmed; verified download of the updated CAMPPlus model, offline migration of family/preferences and labeled sample data, creation of a shared comparison plan and successful candidate training (257/257 training samples). Candidate activation and verified active model/profile pair passed. Four physical satellites submitted fresh wake-word samples across the three tested ESPHome component version families; three live recognitions matched the enrolled speaker, one returned UNKNOWN below the configured acceptance threshold. All four fresh WAVs were available for labeling. MQTT-connected FULL CONTEXT and NORMAL health were observed; recognition latencies were 509–617 ms in these four trials. Native personalized response and preference-based calendar automations passed the operator's end-to-end tests on 2026-12-29. The 1.0 ARM64 clean-install smoke test and AMD64 CI container preflight passed. Daily status report delivery and active-profile sample accounting also confirmed. Broader hardware qualification, full AMD64 Supervisor deployment and backup restore remain unverified.
- Added the planned development roadmap to the main README (additional recognition models, optional false-wake suppression and permission-aware LLM family context).

## 0.99 — final pre-release update test

Version-only test before the initial public 1.0 release. Synchronized the App manifest, Docker build version, frontend cache key and App setup documentation. No functional code, configuration schema, ESPHome component or public changelog changes. Native HA update from 0.2.12-dev6 to 0.99 passed operator validation on 2026-12-29: update discovery and installation, Ingress, normal health, full-context operation and successful speaker recognition (574.7 ms). MQTT was deliberately not enabled in this test. The GitHub Actions preflight passed. The operator then confirmed removal of the test App and its data before clean 1.0 installation.

## 0.2.12-dev6 — native update test

Version and cache-key increment only; no functional code or configuration schema changes. The first public installation, isolated startup, Ingress, automatic legacy CAMPPlus model acquisition, preference assignment and retired preference-ID protection were confirmed by the operator on dev5. Use dev6 to verify the native HA Update workflow and persistent state. No 1.0 release yet.

## 0.2.12-dev5 — installation preview

- First clean, public HA App repository based on the accepted 0.2.12-dev4 UI.
- Native App repository metadata, documentation links and Apache-2.0 source license.
- Removed obsolete single-device startup guard and configuration option; the existing persistent per-satellite allowlist remains authoritative and defaults to deny.
- Removed hard-coded satellite suggestions and redundant MQTT device-name mappings; existing persisted device bindings are preserved by ordinary in-place upgrades.
- Generic synthetic test identifiers; no household recordings, personal profiles or credentials included.
- Labeling remains two columns on wide screens and one on mobile; no new recognition features.

Local static, Python regression and frontend smoke checks passed. Target Supervisor builds, live installation/update/migration and backup/restore remain pending. This is not the 1.0 release.
