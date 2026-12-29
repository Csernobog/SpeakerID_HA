# Installation and release acceptance

Release candidate sequence: 0.2.12-dev5 (first clean public install), then 0.2.12-dev6 (version-only update) to validate Supervisor update behavior. Final 1.0 clean-install and live acceptance completed on 2026-12-29.

| Check | Status |
| --- | --- |
| Dev4 UI desktop two columns, mobile one column | Accepted on existing installation |
| Public package static and Node frontend checks | Passed locally |
| Python offline regression scripts | Passed locally (synthetic fixtures) |
| Repository discovery/install AMD64 | Pending |
| Repository discovery/install ARM64 | Passed on Raspberry Pi 4 (1.0) |
| Repository discovery, installation, isolated startup and Ingress on operator test host | Passed on dev5; runtime architecture not independently inspected |
| Automatic legacy CAMPPlus download and hash identification | Passed on dev5 |
| Preference deletion/retired ID protection and new assignment | Passed on dev5 |
| Capture, MQTT and recognition after clean install | Passed on 1.0 with four physical satellites, including UNKNOWN rejection |
| Native same-repository update discovery, version comparison, changelog, installation and running state | Passed dev5 → dev6 on operator test host |
| Persistence of synthetic person ID, display name, aliases, preference definition and assignment | Passed dev5 → dev6 |
| Legacy CAMPPlus model availability and hash identity after update | Passed dev5 → dev6; no fresh-download observation in current process |
| Persistence of WAVs, labels, active profiles, device policy and configuration/port settings | Pending; not exercised by the empty-sample update |
| Backup/restore and migration from local app | Family/preferences and labeled WAV migration passed; full backup/restore pending |
| WARNING/CRITICAL, recovery without restart and eligible cleanup on target | Pending |
| ESPHome 2026.11.3 source and upstream license review | Passed; published hardware-pilot source, public Git-source build and isolated App capture pending |
| ESPHome other component versions and broader hardware qualification | Live capture tested with 2026.10.x, 2026.11.x and 2026.12.x variants; broader qualification pending |

Treat the app as experimental. Never fill a live HA disk to test storage failure; simulate free-space thresholds on isolated test systems.

## Operator acceptance — 2026-12-26

The public repository appeared in the native App Store, dev5 installed and started independently of the existing local app, and the original CAMPPlus model was automatically acquired. The native Update dialog showed dev5 → dev6 and rendered the changelog; Keep backup of the last version was enabled. After update, dev6 reports Running, Ingress opens, the synthetic person and associated preference remain, and More Info reports one person, model available (`campplus_legacy`), zero samples and no trained profile. This is a successful installation/update smoke test, not full recognition or migration acceptance. Backup creation was requested in the UI; restore has not been tested. Runtime architecture has not been independently recorded.

## Operator acceptance — 2026-12-29

The 1.0 ARM64 clean installation, MQTT connection, updated CAMPPlus model acquisition, offline family/preferences and labeled sample migration, shared comparison plan, candidate training and activation, fresh capture from four satellites, successful recognition and threshold-based UNKNOWN rejection, personalized response and preference-based calendar automations, and daily status report were confirmed. The 1.0 AMD64 CI container preflight passed. Live AMD64 Supervisor installation, full backup restoration and broader hardware qualification remain pending.

## Suggested clean install
1. Use a separate HAOS system; add the repository, inspect the app card, install 1.0.
2. Confirm image/manifest versions, start, Ingress, `/health`, discovery, model acquisition.
3. Create synthetic person/preferences and collect consenting non-sensitive samples from compatible firmware; label/train/activate and test MQTT.
4. Save an app-inclusive backup. Install the next version via the native Update button; compare sample counts, model identity, profiles, person/preference and device policy before and after.
5. Test restore on a disposable instance. Local and repository identities differ; keep original backups intact, do not assume automatic migration.

Known limitation: avoid underscores in firmware X-Device-ID; the current filename parser treats underscores as separators. Report reproducible defects without private data.
