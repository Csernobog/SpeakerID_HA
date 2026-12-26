# ESPHome component status

The `micro_wake_word_speaker_ID` component and HA App have independent release lifecycles.

| ESPHome version family | Status |
| --- | --- |
| 2026.10.x | Operating reference family; exact public source/variant and upstream notices must be verified before publication |
| 2026.11.3 | Experimental port; hardware regression and source qualification required |
| 2026.12.1 | Experimental port; hardware regression and source qualification required |

No component is shipped in this initial App installation preview. Existing test firmware can be used by its operator; new users must wait for an explicitly qualified component and its matching configuration example. Do not upgrade ESPHome merely because a newer release exists. The C++/runtime parts derived from ESPHome will retain GPLv3 and the Python/other parts MIT under upstream terms: https://github.com/esphome/esphome/blob/dev/LICENSE.

The wire contract is in the [App setup guide](../speakerid_ha/DOCS.md). No private device YAMLs will be included.
