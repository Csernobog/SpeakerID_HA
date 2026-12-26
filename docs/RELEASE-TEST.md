# Installation preview acceptance

Release candidate sequence: 0.2.12-dev5 (first clean public install), then 0.2.12-dev6 (version-only update) to validate Supervisor update behavior. No public 1.0 tag or announcement until acceptance.

| Check | Status |
| --- | --- |
| Dev4 UI desktop two columns, mobile one column | Accepted on existing installation |
| Public package static and Node frontend checks | Passed locally |
| Python offline regression scripts | Passed locally (synthetic fixtures) |
| Repository discovery/install AMD64 | Pending |
| Repository discovery/install ARM64 | Pending |
| Repository discovery, installation, isolated startup and Ingress on operator test host | Passed on dev5; runtime architecture not independently inspected |
| Automatic legacy CAMPPlus download and hash identification | Passed on dev5 |
| Preference deletion/retired ID protection and new assignment | Passed on dev5 |
| Capture, MQTT and recognition after clean install | Pending |
| Same-repository update preserving `/data`, models, labels, profiles, preferences, settings | Pending |
| Backup/restore and migration from local app | Pending |
| WARNING/CRITICAL, recovery without restart and eligible cleanup on target | Pending |
| ESPHome component source/licensing and version qualification | Pending |

Treat the app as experimental. Never fill a live HA disk to test storage failure; simulate free-space thresholds on isolated test systems.

## Suggested clean install
1. Use a separate HAOS system; add the repository, inspect the app card, install 0.2.12-dev5.
2. Confirm image/manifest versions, start, Ingress, `/health`, discovery, model acquisition.
3. Create synthetic person/preferences and collect consenting non-sensitive samples from compatible firmware; label/train/activate and test MQTT.
4. Save an app-inclusive backup. Install the next version via the native Update button; compare sample counts, model identity, profiles, person/preference and device policy before and after.
5. Test restore on a disposable instance. Local and repository identities differ; keep original backups intact, do not assume automatic migration.

Known preview limitation: avoid underscores in firmware X-Device-ID; the current filename parser treats underscores as separators. Report reproducible defects without private data.
