# LIORA SpeakerID – App setup

![LIORA SpeakerID – personalized voice assistant, illustrative example](https://raw.githubusercontent.com/Csernobog/SpeakerID_HA/main/docs/assets/speakerid-header.webp)

**Version 1.0** — verify in a test HA installation first.

## How it works

![SpeakerID and Assist parallel processing diagram](https://raw.githubusercontent.com/Csernobog/SpeakerID_HA/main/docs/assets/speakerid-pipeline-en.webp)

*Illustration of the parallel processing paths. SpeakerID analyzes the short wake-word sample; Assist STT transcribes the request audio, while intent interpretation happens downstream. SpeakerID does not block Assist, and its result may arrive later or be UNKNOWN.*

[Magyar nyelvű ábra](https://github.com/Csernobog/SpeakerID_HA/blob/main/docs/hu/README.md#rendszerfelépítés)

## Setup

1. Configure the MQTT broker host, port and credentials on the App configuration page (enable the HA MQTT integration).
2. Save the configuration, click **Start**, and open the web interface; inspect Running state, App Health, model and MQTT. **Show in sidebar** is recommended for quick access. Enable **Watchdog** after the first successful start so Supervisor can restart the app if its sample collector API stops responding; this does not verify recognition accuracy or MQTT connectivity.
3. Devices: select a discovered Assist Satellite; enter its exact firmware X-Device-ID and explicitly enable capture. Use alphanumeric or hyphenated firmware capture IDs (no underscores in this preview; filenames use underscores as separators).
4. On compatible satellite firmware, set the capture URL to `http://<HA-IP>:1824/api/speaker/sample`. Do not expose this port to the internet. Stock firmware will not send samples.
5. Family → Person: register stable person IDs. Model → Labeling: review/label captured WAVs. Model → Setup/Train: obtain a model, train a candidate and explicitly activate its verified model/profile pair.
6. Preferences and Family → Mapping: define optional values and selectively enable Publish for use in HA. Services → Standalone HA access is optional and disabled by default.

SpeakerID is not authentication. Back up the entire app before updates. Sample export is not a full app backup.

[Full EN guide](https://github.com/Csernobog/SpeakerID_HA/blob/main/docs/en/README.md) · [Magyar útmutató](https://github.com/Csernobog/SpeakerID_HA/blob/main/docs/hu/README.md) · [Known limitations](https://github.com/Csernobog/SpeakerID_HA/blob/main/docs/RELEASE-TEST.md)
