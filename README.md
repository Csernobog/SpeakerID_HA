# LIORA SpeakerID for Home Assistant

![LIORA SpeakerID – personalized voice assistant, illustrative example](docs/assets/speakerid-header.webp)

Local speaker identification and personal context for Home Assistant. Identify a trained speaker from short wake-word audio and expose their selected preferences to native HA automations, templates and dashboards. No external LLM is required.

## How it works

![SpeakerID and Assist parallel processing diagram](docs/assets/speakerid-pipeline-en.webp)

*Illustration of the parallel processing paths. SpeakerID analyzes the short wake-word sample; Assist STT transcribes the request audio, while intent interpretation happens downstream. SpeakerID does not block Assist, and its result may arrive later or be UNKNOWN.*

**Important:**
**Not authentication.** Speaker scores are probabilistic; recognition and the Assist request are asynchronous. Never use a voice match alone for sensitive authorization. Keep samples, profiles, preferences and backups private; never expose the collector to the internet.

## Installation
[![Add the app repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA)

The button opens the list of repositories known to Home Assistant. Find **LIORA SpeakerID for Home Assistant** (SpeakerID_HA), select **LIORA SpeakerID**, and install it.

Manual Installation:<br/>
Requires Home Assistant with Supervisor-managed Apps (for example HAOS). Add `https://github.com/Csernobog/SpeakerID_HA` in Settings → Apps → Install app → Repositories, or use the button above. Open **LIORA SpeakerID**, install, configure MQTT and start. The Supervisor builds the container on-device; the manifest declares aarch64 and amd64.

The matching ESPHome wake-word capture component is required for sample collection. Stock Assist satellites do not send these recordings. The separately versioned ESPHome components are available, see the compatibility table and example. 

## Components and documentation

- [Home Assistant App](speakerid_ha/README.md)
- [English guide](docs/en/README.md)
- [Magyar útmutató](docs/hu/README.md)
- [ESPHome component compatibility and publication status](esphome/COMPATIBILITY.md)
- [Changes](speakerid_ha/CHANGELOG.md) 
- [Third-party notices](THIRD_PARTY.md)

## Quick Start – Fast Run:
Set up a compatible ESPHome satellite → Install the App → Configure MQTT (connection & authentication) → Start the App → Devices: enable your satellite → Use it & collect samples → Create your family members & preferences (optional) → Train and activate the model once you have enough samples → Enjoy :)

Project-owned HA App source and documentation: [Apache-2.0](LICENSE). Third-party code and models retain their own licenses.

## Planned development

- Add support for new speaker recognition models and compare their performance.
- Optional recognition-based suppression of false wake-word activations.
- Provide structured family context to LLMs, with explicit control over which information is shared.

These are planned enhancements, not features of the current 1.0 release.

## Support the project

LIORA SpeakerID is a hobby project developed and tested in a real Home Assistant environment. If it makes your smart home a little more personal, consider buying me a coffee to support continued development, testing and documentation. Your support is entirely optional and always appreciated!

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/csernobog)
