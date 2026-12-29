# micro_wake_word_speaker_ID — ESPHome 2026.10.2

This external component retains native wake-word detection and adds local PCM capture for SpeakerID_HA. It requires a working ESP32/PSRAM Assist firmware and two 96,000-byte capture buffers. Normal Assist operation does not depend on SpeakerID results.

The maintainer has tested this variant in working firmware with ESPHome **2026.10.2**. Other versions and hardware are not guaranteed. The published source preserves the tested workshop implementation; only non-executable publication notices have been added to modified files. The repository-based installation has not been independently hardware-tested here.

## Integration

Use the [YAML example](example.yaml) or follow the [compatibility and installation guide](../../../COMPATIBILITY.md). Select the matching component, merge the example into your existing configuration, and use your actual HA host, collector port, MWW ID and allowed device ID.

## Source and licensing

The standard, non-watchdog workshop variant is published here. The runtime base matches ESPHome 2026.10.2; the retained Python, automation header and model-data source match the ESPHome 2026.9.1 lineage. Compared with that upstream lineage, the modified C++ files are `micro_wake_word.cpp` and `micro_wake_word.h`. See [ESPHome 2026.9.1](https://github.com/esphome/esphome/tree/2026.9.1/esphome/components/micro_wake_word) and [ESPHome 2026.10.2](https://github.com/esphome/esphome/tree/2026.10.2/esphome/components/micro_wake_word).

The original upstream [LICENSE](LICENSE) is included. C++/runtime source remains GPLv3; Python/other upstream source remains MIT. No private device config or data is included.
