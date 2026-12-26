# LIORA SpeakerID for Home Assistant

![LIORA SpeakerID – personalized voice assistant, illustrative example](docs/assets/speakerid-header.webp)

Local speaker identification and personal context for Home Assistant. Identify a trained speaker from short wake-word audio and expose their selected preferences to native HA automations, templates and dashboards. No external LLM is required.

**Installation preview: 0.2.12-dev6.** The 1.0 release has not been announced. Initial repository discovery, installation, startup, Ingress and automatic model download passed on the operator's test host. Native update and synthetic person/preference persistence passed; backup/restore and remaining target-architecture verification are pending.

[![Add the app repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA)

## How it works

![SpeakerID and Assist parallel processing diagram](docs/assets/speakerid-pipeline-en.webp)

*Illustration of the parallel processing paths. SpeakerID analyzes the short wake-word sample; Assist STT transcribes the request audio, while intent interpretation happens downstream. SpeakerID does not block Assist, and its result may arrive later or be UNKNOWN.*

[Magyar nyelvű magyarázó ábra](docs/hu/README.md#rendszerfelépítés)

## Installation

Requires Home Assistant with Supervisor-managed Apps (for example HAOS). Add `https://github.com/Csernobog/SpeakerID_HA` in Settings → Apps → Install app → Repositories, or use the button above. Open **LIORA SpeakerID**, install, configure MQTT and start. The Supervisor builds the container on-device; the manifest declares aarch64 and amd64.

Use a separate test environment first. Do not remove your existing local app to try this repository; repository apps have different identities and persistent storage.

## Components and documentation

- [Home Assistant App](speakerid_ha/README.md)
- [English guide](docs/en/README.md) · [Magyar útmutató](docs/hu/README.md)
- [ESPHome component compatibility and publication status](esphome/COMPATIBILITY.md)
- [Installation acceptance checklist](docs/RELEASE-TEST.md)
- [Changes](speakerid_ha/CHANGELOG.md) · [Third-party notices](THIRD_PARTY.md)

The matching ESPHome wake-word capture component is required for sample collection. Stock Assist satellites do not send these recordings. The separately versioned ESPHome 2026.11.3 component is available for hardware-pilot testing; see the compatibility table and example. Other versions remain pending.

**Not authentication.** Speaker scores are probabilistic; recognition and the Assist request are asynchronous. Never use a voice match alone for sensitive authorization. Keep samples, profiles, preferences and backups private; never expose the collector to the internet.

Project-owned HA App source and documentation: [Apache-2.0](LICENSE). Third-party code and models retain their own licenses.
