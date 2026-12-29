# ESPHome component compatibility

The `micro_wake_word_speaker_ID` external component and the Home Assistant App have independent release lifecycles. Choose the component that matches your ESPHome version. There is no need to upgrade a working ESPHome installation just to install SpeakerID.

## Available components

| Component version | Tested ESPHome version | Download / source |
| --- | --- | --- |
| 2026.10 | 2026.10.2 | [2026.10 component](components/micro_wake_word_speaker_ID/2026.10/) · [YAML example](components/micro_wake_word_speaker_ID/2026.10/example.yaml) |
| 2026.11 | 2026.11.3 | [2026.11 component](components/micro_wake_word_speaker_ID/2026.11/) · [YAML example](components/micro_wake_word_speaker_ID/2026.11/example.yaml) |
| 2026.12 | 2026.12.1 | [2026.12 component](components/micro_wake_word_speaker_ID/2026.12/) · [YAML example](components/micro_wake_word_speaker_ID/2026.12/example.yaml) |

All three variants have been tested in working firmware by the project maintainer. Only the exact ESPHome versions listed above are confirmed; other patch releases may require additional testing.

**2026.12 backward compatibility:** attempts to use the 2026.12 component in complete firmware builds with ESPHome 2026.10.2 and 2026.11.3 failed. The failures occurred during firmware configuration/build validation, so standalone component incompatibility was not isolated. Backward compatibility is not supported or established; use the matching 2026.10 or 2026.11 variant instead.

## Installation

Start with an existing, working ESPHome Assist satellite (ESP32 with PSRAM). Choose **one** of the following methods. The examples below use 2026.11; replace the version in the path with the variant matching your ESPHome installation.

### Option 1 – Use the component directly from GitHub

Add this fragment to your satellite configuration:

```yaml
external_components:
  - source:
      type: git
      url: https://github.com/Csernobog/SpeakerID_HA
      ref: main
      path: esphome/components/micro_wake_word_speaker_ID/2026.11
    components: [micro_wake_word]
    refresh: never
```

For reproducible builds, replace `main` with a known working commit SHA or release tag. Keep the ESPHome version and component reference recorded with your firmware configuration.

### Option 2 – Download and install locally

[Download the repository ZIP](https://github.com/Csernobog/SpeakerID_HA/archive/refs/heads/main.zip), or clone the repository. Copy the complete selected version directory, including its `micro_wake_word` folder and `LICENSE`, into your ESPHome configuration directory. For example, relative to your device YAML:

```text
my_components/
└── micro_wake_word_speaker_ID/
    └── 2026.11/
        ├── LICENSE
        └── micro_wake_word/
            ├── __init__.py
            ├── micro_wake_word.cpp
            └── ... (all other component files)
```

Reference the parent directory of the `micro_wake_word` folder:

```yaml
external_components:
  - source:
      type: local
      path: my_components/micro_wake_word_speaker_ID/2026.11
    components: [micro_wake_word]
```

### Enable SpeakerID sample capture (both methods)

Merge the following into your existing `substitutions:` and `esphome:` sections. Do not duplicate YAML keys.

```yaml
substitutions:
  speaker_id_url: "http://HA_IP:1824/api/speaker/sample"
  speaker_id_device: "study-sat"

esphome:
  on_boot:
    priority: -100
    then:
      - lambda: |-
          id(mww).enable_sample_capture(
            "${speaker_id_url}",
            "${speaker_id_device}"
          );
```

Replace `HA_IP` with the IP address of your Home Assistant host, use the actual collector port if different, and replace `mww` with your existing `micro_wake_word` component ID. The capture device ID must match the enabled firmware ID in the SpeakerID App's Devices page.

Retain your working microphone, wake-word models and normal Assist configuration. The extension sends a short PCM sample asynchronously; ordinary Assist operation does not depend on recognition. Build the firmware first, then test normal Assist operation and sample collection before deploying it to other devices.

## Source and licenses

These components derive from ESPHome and retain the original upstream licensing (GPLv3 for C++/runtime sources and MIT for Python/other upstream files). Each version directory includes the upstream LICENSE and source notes; they are not covered by the HA App's Apache-2.0 license.

See the [App setup guide](../speakerid_ha/DOCS.md) for the collector's wire contract. Keep the collector on your local network and collect audio only with appropriate consent. No private device YAMLs, credentials, recordings or profiles are included.
