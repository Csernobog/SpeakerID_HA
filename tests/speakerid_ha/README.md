# SpeakerID HA developer checks

This repository-only directory is outside the Home Assistant App's Docker build context. It contains the synthetic regression tests, frontend smoke test and static packaging preflight. No test scripts are installed in the production App container.

From the repository root:

```sh
python -m pip install PyYAML
python tests/speakerid_ha/check_app.py
node --check speakerid_ha/app/ui/shell.js
node tests/speakerid_ha/test_ui_frontend.js
docker build --build-arg BUILD_ARCH=amd64 -t liora-speakerid-preflight:ci ./speakerid_ha
docker run --rm --network none --mount "type=bind,source=$PWD/tests/speakerid_ha,target=/tests,readonly" --entrypoint sh liora-speakerid-preflight:ci -ec 'set -- /tests/test_*.py; test -f "$1"; for t in "$@"; do python "$t"; done'
```

The Python scripts run against the same production image that is installed by Home Assistant, with the test code mounted read-only only during CI. Test data is synthetic; the suite does not require the live HA instance or access to personal data. These tests do not replace clean installation or hardware validation.
