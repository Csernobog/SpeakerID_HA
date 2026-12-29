# LIORA SpeakerID – User guide

![LIORA SpeakerID – personalized voice assistant, illustrative example](../assets/speakerid-header.webp)

## System architecture

SpeakerID_HA answers the question “Who spoke?”; Assist STT answers “What was said?”.<br/>A compatible satellite sends a short PCM wake-word sample in parallel with the normal Assist pipeline. The HA App saves the received sample locally, processes it with the CAMPPlus model, and publishes the recognition result and preferences authorized for publication via MQTT – no external LLM is required. The recognition result is published in the satellite's own speaker recognition sensor. The sensor contents are not saved persistently; restarting HA clears the last recognition data.

An Assist Satellite built with the stock ESPHome MWW component does not send this sample on its own. The custom MWW component developed for SpeakerID_HA is required (see below).

## Operating model

![Diagram of parallel SpeakerID and Assist STT processing](../assets/speakerid-pipeline-en.webp)

*Illustration of parallel processing. SpeakerID analyzes the short wake-word audio sample; Assist STT transcribes the audio of the request, and the command is interpreted in the next step. SpeakerID does not block Assist: its result may arrive later or be `UNKNOWN`.*

## Requirements

- HAOS or a Supervisor-managed Apps environment.
- MQTT broker and HA MQTT integration (e.g. Mosquitto).
- [Compatible firmware](../../esphome/COMPATIBILITY.md) for the satellites.

The manifest specifies ARM64 and AMD64 architectures.

## Installation

### Automatic installation

[![Add the app repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FCsernobog%2FSpeakerID_HA)

The button opens the list of app repositories known to Home Assistant. Find **LIORA SpeakerID for Home Assistant** (SpeakerID_HA), select the **LIORA SpeakerID** app within the repository, and install it.

### Manual installation

Settings → Apps → Install app → Repositories, then add the following URL: `https://github.com/Csernobog/SpeakerID_HA`<br/>Refresh the apps (top-right button), then select and install the LIORA SpeakerID app.<br/>Supervisor builds the required container image locally.

## First start and app configuration

![LIORA SpeakerID – App](../assets/speakerid_App.webp)

After successful installation, the default configuration values are available on the Configuration tab. MQTT credentials still need to be configured. These settings can be changed before the first start or at any later time:

- MQTT settings: `mqtt_host`, `mqtt_port`, `mqtt_user`, `mqtt_password`, `mqtt_prefix`
- Model settings: `threshold`: recognition threshold, `margin`: separation threshold

- `auto_download_model`: ON/OFF
- `daily_summary`: ON/OFF – daily summary (collected/labeled samples, recommendations)

- Training-related settings:
  - `sample_goal`: recommended minimum total number of samples for training
  - `person_goal`: recommended number of samples per person for training
  - `wav_quota_mb`: disk space available to the app for samples (for automatic cleanup – see below)
  - `free_reserve_mb`: minimum free disk space reserved for HA (for automatic cleanup – see below)
  - `unlabeled_retention_days`: retention period for unlabeled samples, in days
  - `auto_cleanup`: ON/OFF – automatic cleanup switch (see below)

- Network settings: API port for receiving samples (default: 1824).

Save the configuration, then click **Start** on the app's information page. Saving configuration changes while the app is running restarts it.

- **Show in sidebar:** recommended for quick access to the user interface.
- **Watchdog:** recommended after the first successful start. Supervisor checks the availability of the sample collector API and restarts the app if necessary. This does not verify recognition accuracy or MQTT connectivity.

## User interface

The user interface can be opened by clicking the app's Open Web UI button.

### Header

![LIORA SpeakerID – Header](../assets/speakerid_Header.webp)

The header is visible in every state and displays the following information:<br/>Running state, App health, Model, MQTT status.

Below it are the last recognized person's identifier and score (or UNKNOWN), the identifier of the device that sent the last sample, the recognition time, and a timestamp.<br/>HU/EN language switch – save the form first!

The More Info button provides additional information about the system's operating parameters:

![LIORA SpeakerID – More Info](../assets/speakerid_Moreinfo.webp)

#### App running states

| State | Meaning |
| --- | --- |
| SETUP REQUIRED (`SETUP_REQUIRED`) | No enabled satellite; no sample collection. |
| COLLECTING (`COLLECTING`) | Sample collection is working; no persons have been registered. |
| MAPPING AVAILABLE (`MAPPING_AVAILABLE`) | Samples can be labeled; there is no trained profile. |
| FULL CONTEXT (`FULL_CONTEXT`) | Recognition is working. |

#### App health states

| State | Meaning |
| --- | --- |
| NORMAL (`NORMAL`) | Normal sample storage and recognition. |
| WARNING (`WARNING`) | Operation continues, but a HA warning is displayed when the WAV quota reaches 80% or free storage reaches twice the reserve. |
| PROTECTED (`PROTECTED`) | Persistent sample collection stops. A trained engine can recognize speakers from temporary WAV files; new samples are automatically deleted after recognition. New model operations are blocked (download, switch, training). Cleanup is available. |
| CRITICAL (`CRITICAL`) | New recordings and recognition are rejected (HTTP 507). Cleanup is available. |

### Menu sections

### Family

The Family menu contains two submenus:

#### Person

Create the persons the app should recognize by their voice when they use the wake word.

![LIORA SpeakerID – Family](../assets/speakerid_Family1.webp)

| Field | Meaning |
| --- | --- |
| **Internal ID** | Internal identifier – select a list entry (select an empty entry to create a new person). |
| **New identifier** | New unique identifier. |
| **Display name** | Name displayed on screen. |
| **Forms of address (comma separated)** | Form of address (multiple forms can be separated by commas). |
| **Delete** | Deletes the person. Deletion does not free the unique identifier; it simply stops being used. |
| **Save** | Saves changes. |

#### Mapping

Assign personal preferences that the system publishes in the recognition sensor after successful recognition. See the following section for details.

### Preferences

After successful recognition, the system can also publish individually authorized preferences. Examples include a personal HA entity (calendar, light, etc.), a personal HA area, or a value that cannot be read directly from HA, handled as a string of up to 2,048 characters (email address, profile picture, etc.). This gives users complete freedom to design their own workflows following successful recognition. See, for example, the calendar automation in the Cookbook.

![LIORA SpeakerID – Preferences](../assets/speakerid_Preferences.webp)

| Field | Meaning |
| --- | --- |
| **Preference key** | Internal identifier – select a list entry (select an empty entry to create a new preference). |
| **Label** | New unique identifier. |
| **Target type** | HA Entity, HA Area, or String. |
| **Description** | Short description of the preference. |
| **Notes** | Notes. |
| **Entity domain (optional)** | Optional HA entity domain, e.g. `light`, `switch`, etc. All entities in that domain are offered when assigning personal preferences. |
| **Publish to automation / authorized standalone HA access** | Publishes the preference in the HA sensor `sensor.speakerid_ha_family_descriptor`. |
| **Delete** | Deletes the preference. Deletion does not free the unique identifier; it simply stops being used. |
| **Save** | Saves changes. |

The preferences you create can be assigned to persons in the Family → Mapping menu described above, where their values can also be set.

![LIORA SpeakerID – Mapping](../assets/speakerid_Preferences_mapping.webp)

| Field | Meaning |
| --- | --- |
| Person | List – the selected person's identifier. |
| Preference key | List – preference identifier. |
| HA target or Value | **Select or enter the preference value here.** |
| Personal note | Personal note. |
| Share with family (name-based resolution; does not change HA publication) | Shares the preference with the family – a planned future feature (name-based resolution: one person asks about another person's calendar events). |
| Connect | Connects a preference to a person (save, edit and save). |
| Disconnect | Removes the connection between the preference and the person – the preference is no longer published for that person upon recognition. |
| Person details | Popup showing all preferences assigned to the selected person. |

### Devices

![LIORA SpeakerID – Devices](../assets/speakerid_Devices.webp)

This page shows the list, names and status of Assist Satellites registered in HA. (The app lists not only online satellites, but also registered devices that are currently unavailable.)

By default, Firmware X-Device-ID is the device name, but it can be changed to another value – the SpeakerID_HA API uses it to identify and save received samples – [it must match the value configured in the device firmware](#firmware).

The Enabled switch controls whether samples from that device are accepted: when enabled, the API accepts, saves and processes the sample (HTTP 200 response); when disabled, it rejects the sample (HTTP 403 response).

Save – saves changes.

### Model

![LIORA SpeakerID – Model](../assets/speakerid_Modell1.webp)

#### Labeling

Use this page to listen to saved samples and assign them to persons. The Unknown (`UNKNOWN`) and False trigger (`FALSE_TRIGGER`) labels do not identify positive person samples for training. A false trigger may occur when a satellite wakes without anyone intentionally saying the wake word, for example because of something heard on TV. Individual samples can also have notes and can be downloaded one at a time by clicking the three dots.

The Filter at the top allows you to filter samples, for example to check the number of samples belonging to a particular person or the number of unlabeled samples.

When the minimum sample count conditions set in the configuration are met, the system sends a notification to begin labeling and training.

![LIORA SpeakerID – Labeling notification](../assets/speakerid_Labeling_message.webp)

#### Train

![LIORA SpeakerID – Train](../assets/speakerid_Model_Train.webp)

**Shared comparison plan**

A comparison plan can be created to measure the training results when a model is retrained later or a different model is used.

Creating a shared comparison plan is optional. If the user does not want to compare different models objectively, training can use all labeled person samples. In this case, no independent test dataset is available to measure recognition accuracy.

_Comparison of the two training modes_

| Feature | Without a comparison plan | With a comparison plan |
| --- | --- | --- |
| Training can be started | 🟢 Yes | 🟢 Yes |
| Samples used | All labeled person samples | Selected training samples |
| Independent test samples | 🔴 No | 🟢 Yes |
| Profile candidate created | 🟢 Yes | 🟢 Yes |
| Objective model comparison | 🔴 Not guaranteed | 🟢 On the same dataset |
| Active recognition remains unchanged | 🟢 Yes | 🟢 Yes |

Created comparison plan

![LIORA SpeakerID – Shared comparison plan](../assets/speakerid_Shared_comparsion_plan.webp)

**Training**

Start training with the selected model. The training status is shown in the lower section. Training does not automatically activate the completed model; this must be done manually in the Setup menu.

#### Compare – 🚧 Under development

![LIORA SpeakerID – Compare](../assets/speakerid_Compare1.webp)

The current implementation supports objective comparison of the supported recognition models. Comparing training datasets of different sizes, tracking training effectiveness over time, and adding further models may be implemented in later development cycles.

#### Setup

![LIORA SpeakerID – Setup](../assets/speakerid_Model_setup.webp)

**Model acquisition:** Currently used to download a newer version of the CAMPPlus model in use. Other models are planned for the future.

**Previous working model and profile:** Switch back to an older, trained and working model profile.

**Activate profile candidate:** Activates the trained model–profile pair. Activation is important; otherwise recognition will not use it! After successful activation, the model appears in **Active model and profile**.

#### Recommended training workflow

1. Model → Setup: Check the available and installed models. If necessary, download the appropriate CAMPPlus variant from the catalog. The download is checked for integrity; the active model remains unchanged.
2. Model → Train: Select the installed model. Start manual training using the labeled samples. For comparison, create a shared split plan beforehand and use the same plan for both training runs.
3. Training creates a new profile candidate; the active recognition engine is not replaced. Progress can be monitored and the process can be canceled.
4. (Optional) Model → Compare: Select two candidates trained using the same plan and start the evaluation. The result can be exported to CSV.
5. Model → Setup: Explicitly confirm activation of the selected model–profile pair. If performance deteriorates, restore the previous working pair.

- Collect samples during natural use, preferably speaking the wake word from different positions relative to the satellite. If you are impatient, sit in front of it and wake it up 10 times! :)
- If you have multiple devices, repeat the sample collection on each, since their audio settings may differ.
- Listen to the samples and label them on the Model → Labeling page. The `UNKNOWN` and `FALSE_TRIGGER` labels do not identify positive person samples for training.
- Collect samples until you reach the default targets: 30 total samples and 10 per person; the technical minimum is 3 valid audio samples per person. Quantity does not guarantee quality.
- If necessary, obtain a newer model in Model → Setup.
- Train the model and use the trained values. As you use it, you will see how well it recognizes each person, and you can later help improve recognition of less reliably recognized speakers by collecting targeted samples, including device-specific samples.
- Retrain the model when you consider it necessary. The existing training settings are saved and preserved during retraining. Compare the results of the two models and activate the new training if recognition improves.

### Services

![LIORA SpeakerID – Services](../assets/speakerid_Services.webp)

Standalone HA access – Publish Family Descriptor independently of voice recognition switch: enables or disables publication of the Family Descriptor to HA.

The next section shows the app status according to the lifecycle states described above.

Cleanup preview – shows the automatic cleanup status according to the classification of the samples in storage:

| Sample status | Meaning |
| --- | --- |
| Protected | Audio samples that the sample library cleanup function cannot delete, regardless of age.<br/>These include:<br/>- Labeled audio samples, including UNKNOWN and FALSE_TRIGGER labels.<br/>- Samples used in previous model training runs.<br/>- Samples selected for model comparison and validation.<br/>- Samples currently being processed for recognition (temporarily).<br/>- Samples with non-standard filenames or unrecognized capture dates (as a precaution).<br/>Removing a label alone does not remove protection if a previous training run or comparison still references the sample. |
| Retained unlabeled | Unprotected, unlabeled audio samples that have not yet reached the configured retention limit.<br/>They remain available for listening, labeling and later training.<br/>The default retention period is 30 days. |
| Eligible unlabeled | Unlabeled audio samples whose retention period has expired and to which no protection condition applies.<br/>They can be deleted by manual or automatic sample library cleanup. |

_Example with a 30-day retention period:_

| Audio sample | Age | Classification |
| --- | --- | --- |
| Labeled APA | 90 days | 🟢 Protected |
| Labeled FALSE_TRIGGER | 60 days | 🟢 Protected |
| Unlabeled, used in previous training | 60 days | 🟢 Protected |
| Unlabeled | 12 days | 🔵 Retained |
| Unlabeled | 45 days | 🟠 Eligible for cleanup |

Dataset export – exports the entire persistent audio sample library in its current state.

_What is included in the export:_

| Data | Included in export? |
| --- | --- |
| Labeled audio samples | 🟢 Yes |
| Unlabeled audio samples | 🟢 Yes |
| Samples used in previous training | 🟢 Yes |
| UNKNOWN and FALSE_TRIGGER samples | 🟢 Yes |
| Eligible samples not yet deleted | 🟢 Yes |
| Label database | 🟢 Yes |
| Temporary audio samples | 🔴 No |
| Recognition models (ONNX) | 🔴 No |
| Trained person profiles | 🔴 No |
| Family Descriptor and preferences | 🔴 No |
| App settings | 🔴 No |

## Sample collection API

The firmware endpoint is `http://<HA-IP>:1824/api/speaker/sample` (container: 8124).

POST: `application/octet-stream`, 16 kHz, 16 bit, mono PCM, max. 160,000 bytes/5 s; `X-Device-ID` is required, `X-Wake-Word` is optional.

Messages visible in the app log:

- HTTP 200 = successful reception only
- HTTP 403 = disabled device
- HTTP 422 = sample cannot be processed
- HTTP 507 = critical storage state

Expected sample parameters:

| Parameter | Expected value |
| --- | --- |
| Sampling rate | 16,000 Hz |
| Number of channels | 1 (mono) |
| Resolution | 16-bit PCM |
| Minimum duration | 1 second |
| Minimum RMS signal level | 0.001 |
| Sample values | Finite numbers |

The Ingress user interface uses a separate port, 8099.

**Do not expose the receiving port to the internet: configuring a device list is not equivalent to cryptographic authentication.**

## Cookbook

### Integrating the custom MWW_SpeakerID component into ESPHome

<a name="firmware"></a>

The stock ESPHome `micro_wake_word` (MWW) component detects the wake word but does not send its audio sample to SpeakerID_HA. This is why the custom `micro_wake_word_speaker_ID` component is required. The component sends a short PCM wake-word audio sample to the SpeakerID_HA sample collection API in parallel with the normal Assist pipeline. Voice assistant operation does not depend on SpeakerID_HA availability or the recognition result.

According to the developer's test results, versioned component variants tested with ESPHome 2026.10.2, 2026.11.3 and 2026.12.1 are available. This does not mean that every release in those version families is compatible. The [compatibility table](../../esphome/COMPATIBILITY.md) documents the current status of published components and verified versions.

**Version tracking:** Record the exact ESPHome version used to build your firmware, together with the corresponding component Git reference (`ref`). Prefer pinning a specific commit or release tag with `refresh: never`. Before updating ESPHome, check compatibility and keep the working firmware configuration; switch to a new version only after a successful build and functional test. The HA App and ESPHome component have independent release lifecycles.

The following example is intended for an existing, working ESPHome 2026.11.3 ESP32 Assist satellite with PSRAM. Adapt the HA IP address, device identifier and MWW identifier to your own device's firmware.

```yaml
# Fragment for an existing ESPHome 2026.11.3 Assist satellite (ESP32 with PSRAM).
# Merge into existing sections; replace host, capture ID and MWW ID as required.
substitutions:
  speaker_id_url: "http://HA_IP:1824/api/speaker/sample"
  speaker_id_device: "studysat"

external_components:
  - source:
      type: git
      url: https://github.com/Csernobog/SpeakerID_HA
      ref: e9bd8acf6a19f46704efa5b8349c2a365c21fa2e
      path: esphome/components/micro_wake_word_speaker_ID/2026.11
    components: [micro_wake_word]
    refresh: never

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

### HA automations

SpeakerID_HA exposes one MQTT Discovery sensor per satellite. The entity name may depend on HA, for example `sensor.studysat_speakerid_ha_speaker_id`. The sensor state is the `speaker_id`; its attributes come from the recognition event.

```yaml
icon: mdi:account-voice
friendly_name: studysat SpeakerID HA Speaker ID
speaker_id: PERSON_1
best_candidate: PERSON_1
score: 0.6724
margin: 0.3332
scores:
  PERSON_1: 0.6724
  PERSON_2: 0.3392
  PERSON_3: 0.2851
threshold: 0.65
min_margin: 0.05
calibrated: false
processing_ms: 518.2
device: studysat
sample_id: 304895770ffebc12c677
last_speak: '2026-12-27T10:18:39.650865+00:00'
sample_retained: true
model_id: campplus_pooling_fix
bundle_id: campplus_pooling_fix-run-20261219T151001Z-4c3ee6edad9c-c09e9a6c357885bf3bc4768adfa33164c357b17d7a0e2f1e4f0b9eebab4409ef
display_name: Person_1
preferences:
  calendar_entity: calendar.person_1
  prefered_room: work_room
  email: person1@email.com
  avatar: /www/SpeakerID_HA/default.jpg
assist_satellite_entity_id: assist_satellite.studysat_respeaker_studysat_assist_segedallomas
```

| Attribute | Meaning |
| --- | --- |
| `speaker_id` / `best_candidate` | Accepted person identifier or UNKNOWN; the best candidate is not necessarily an accepted person. |
| `score` / `margin` / `calibrated` | Similarity, difference between candidates, calibration status. |
| `last_speak` / `sample_id` | Timestamp and sample identifier of the latest observation. |
| `processing_ms` / `sample_retained` | Local processing time in milliseconds; whether the sample was saved persistently. |
| `assist_satellite_entity_id` | The exact configured source satellite entity ID from which the wake word arrived. |
| `display_name` / `preferences` | The accepted current person's display name and published preferences. |

Assist and SpeakerID_HA run in parallel. In my measurements, recognition finishes significantly faster than the automation starts, but this is not guaranteed. When the automation starts, the sensor may still contain the previous result. If necessary, use a conditional, time-limited wait for the new result.

### Examples

#### Example 1: Personalized form of address

This example can be used with any conversation command and HA action. The recognition result only personalizes the form of address in the response; it does not affect execution of the action.

Based on `trigger.satellite_id`, it automatically finds the SpeakerID sensor belonging to the satellite that received the command. If exactly one sensor matches, it reads its attributes once, then checks the source, the recognition result and the 15-second freshness window. After successful recognition, it uses the display name configured in Family → Person; otherwise, the response contains no personal form of address. The freshness window is a heuristic, not authentication, and does not guarantee that recognition belongs to that particular wake event.

In the YAML example, replace the `Any command` conversation command and the zero-second delay marked `Any action` with your own command and action(s). You can also customize the `OK` response text. The response could be “OK Alex!” or simply “OK!” when there is no valid recognition.

[Personalized form of address – YAML example](../../speakerid_ha/examples/automation_personalized_response.yaml)

#### Example 2: “What's on my calendar?”

Create a `calendar_entity` preference definition with the `calendar` domain, enable publication and assign a calendar to each person. The accompanying YAML example in Git looks for exactly one matching sensor based on `trigger.satellite_id`, reads its attributes once, checks the source, the 15-second freshness window and the presence of the calendar, then retrieves and reads aloud the current day's events as text.

[Calendar example](../../speakerid_ha/examples/automation_calendar.yaml)

#### Example 3: Reading preferences in other automations independently of SpeakerID_HA voice recognition

For standalone queries, enable Services → Standalone HA access (disabled by default), enable the definition's Publish to automation / authorized standalone HA access switch, and assign the preference.

The installed app creates a `sensor.speakerid_ha_family_descriptor` sensor with the states `ready`, `disabled`, and `error`. Disabling Standalone HA access does not delete HA history and does not stop per-satellite recognition; it only stops the sensor from updating itself. Non-retained data is refreshed periodically and expires after 60 seconds.

Example: Reading “person” (person identifier) – “favorite_radio” (preference identifier) from the Family Descriptor using Jinja:

```jinja
{% set entity = 'sensor.speakerid_ha_family_descriptor' %}
{% set persons = (state_attr(entity, 'persons') or {}) if is_state(entity, 'ready') else {} %}
{{ persons.get('PERSON_1', {}).get('favorite_radio', '') }}
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No sample | Satellite firmware support, correct IP address/port, exact X-Device-ID and permission, App health and log: HTTP 403: not authorized; HTTP 422: sample cannot be processed; HTTP 507: storage protection. |
| UNKNOWN too often | Listen to the samples; check labels, noise, microphone, number of samples per person and active profile. Do not automatically lower the threshold. |
| No MQTT sensor | Broker address/port/authentication, MQTT integration, connection status, Discovery; wake the satellite again. |
| Missing preference | Person, assignment, the definition's Publish to automation / authorized standalone HA access switch, current recognition and existence of the target entity/area. |
| Model error / hash mismatch | Use only a verified model and its matching profile. Do not override verification; restore the previous pair if necessary. |
| Sample library full | Services: sample library quota, physical free space, protected samples. Export and approved cleanup; do not manually delete referenced files. |

## Privacy and security

- Audio samples, profiles, embeddings and personal preferences may be confidential. Inform members of the household about sample collection and take data handling into account when guests are present.
- Do not publish audio files, label files, biometric profiles, tokens or passwords. Keep backups and exports private!
- Replayed audio, incorrect recognition or delayed MQTT data can mislead the system. **Do not authorize door unlocking, purchases, alarm disarming or access to confidential data solely on the basis of SpeakerID.**

## Reporting issues

During development, I tried to perform every possible test, but bugs may still occur. When reporting an issue, always include the app version, architecture, HA/ESPHome version, steps to reproduce, expected and actual results, and anonymized log excerpts. Do not attach private audio samples or credentials. Please limit reports to SpeakerID_HA issues and do not post “why doesn't it work?” questions about your own automations.
