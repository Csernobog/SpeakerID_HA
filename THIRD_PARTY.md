# Third-party notices

The Apache-2.0 license in this repository is for project-owned HA App code and documentation; it does not relicense third-party software or models. The source-build Dockerfile installs dependencies from upstream channels. No third-party model weights, Python wheels, or private embeddings are shipped in this repository.

| Dependency | Upstream project license / notice |
| --- | --- |
| FastAPI | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE) |
| Uvicorn | [BSD-3-Clause](https://github.com/encode/uvicorn/blob/master/LICENSE.md) |
| Eclipse Paho MQTT Python | [EPL-2.0 or EDL-1.0](https://github.com/eclipse-paho/paho.mqtt.python/blob/master/LICENSE.txt) |
| NumPy | [BSD-3-Clause; wheels can include separately licensed libraries](https://github.com/numpy/numpy/blob/main/LICENSE.txt) |
| sherpa-onnx | [Apache-2.0](https://github.com/k2-fsa/sherpa-onnx/blob/master/LICENSE) |
| 3D-Speaker CAM++ | [Model card, Apache-2.0](https://www.modelscope.cn/models/iic/speech_campplus_sv_zh-cn_16k-common); [3D-Speaker project](https://github.com/modelscope/3D-Speaker) |

The App can download cataloged ONNX artifacts using upstream URLs and SHA-256 integrity checks. The corrected and legacy artifacts are obtained separately; the exact legacy mirror's redistribution terms have not been independently cleared. Do not redistribute model files as part of this repository. A future prebuilt-image distribution needs an inventory/review of exact resolved dependency versions and native libraries.

The separately published [ESPHome 2026.11.3 component](esphome/components/micro_wake_word_speaker_ID/2026.11/) includes the original [MIT/GPLv3 license](esphome/components/micro_wake_word_speaker_ID/2026.11/LICENSE). C++/runtime files remain GPLv3; Python/other upstream files remain MIT. It is not part of the Apache-2.0 HA App.
