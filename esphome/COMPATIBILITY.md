# ESPHome component status

The `micro_wake_word_speaker_ID` component and HA App have independent release lifecycles.

| ESPHome version family | Status |
| --- | --- |
| 2026.10.x | Operating reference family; exact public source/variant and upstream notices must be verified before publication |
| 2026.11.3 | [Published hardware-pilot component](components/micro_wake_word_speaker_ID/2026.11/README.md) with local firmware runtime reported by operator; public-source build and isolated App capture acceptance pending |
| 2026.12.1 | Experimental port; hardware regression and source qualification required |

Use the [2026.11.3 configuration example](components/micro_wake_word_speaker_ID/2026.11/example.yaml) only on that exact ESPHome version and an existing working ESP32/PSRAM Assist satellite. Do not upgrade ESPHome merely because a newer release exists. The C++/runtime parts derived from ESPHome retain GPLv3 and the Python/other parts MIT under upstream terms: see the included component LICENSE.

The wire contract is in the [App setup guide](../speakerid_ha/DOCS.md). No private device YAMLs are included.
