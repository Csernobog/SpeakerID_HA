# micro_wake_word_speaker_ID — ESPHome 2026.11.3

A separately versioned ESPHome external component, derived from [ESPHome 2026.11.3 micro_wake_word](https://github.com/esphome/esphome/tree/2026.11.3/esphome/components/micro_wake_word). The native component remains responsible for wake-word detection and Assist. The SpeakerID extension captures recent microphone PCM while the native microphone path is active and asynchronously sends it to the local HA App. Two 96,000-byte PSRAM capture buffers are required. No SpeakerID result is required for normal Assist operation.

## Qualification

Initial hardware pilot: the 2026.11.3 component was built and run by the project operator in a working ESP32-S3/PSRAM satellite firmware, with continuous playback and no unintended restart reported since the previous day. The public Git-source build and collection into an independent repository-installed App are the next acceptance test. This is not a general hardware compatibility guarantee. Other ESPHome versions are not qualified by this test.

## Integration

Use [the configuration example](example.yaml) with an existing working ESPHome **2026.11.3** Assist firmware. Merge the external component and on-boot action into existing sections (do not duplicate YAML keys). Use your actual MWW component ID, the configured HA collector host/port, and an explicitly allowed capture ID in the App Devices page. Stock wake-word model selection, microphone, and normal Assist callbacks remain unchanged. The example is a fragment, not a standalone device configuration.

The local HTTP receiver accepts PCM (16 kHz, 16-bit mono), `X-Device-ID` and `X-Wake-Word`. Do not expose it to the internet; capture requires the device operator's permission and the consent of recorded speakers. See [App setup](../../../../speakerid_ha/DOCS.md).

## Source and licenses

Upstream [ESPHome 2026.11.3 license](https://github.com/esphome/esphome/blob/2026.11.3/LICENSE) is included verbatim as [LICENSE](LICENSE). C++/runtime files remain GPLv3 and Python/other upstream files MIT. This is not covered by the App's Apache-2.0 license.

The modified files are `micro_wake_word.cpp` and `micro_wake_word.h` (SpeakerID capture buffers, synchronization, microphone callback, detection and asynchronous upload); the remaining six source files are unchanged upstream files. The two modified files include publication notices dated 2026-12-26. No device-specific firmware, credentials, recordings or profiles are included. The original source variant was first validated locally; the publication only adds non-executable notices.
