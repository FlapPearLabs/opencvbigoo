# Changelog

All notable changes to this project will be documented in this file.

## [0.2.0] - 2026-02-20

### Added
- Browser extension panel improvements: three leaderboards (chest/exposure/generous), feedback actions, export trigger.
- Local API endpoints for feedback lifecycle: `/feedback`, `/feedback/suggest-thresholds`, `/feedback/export`, `/heartbeat`, `/cleanup`, `/shutdown`.
- Exposure scoring module with chest ROI pipeline and hybrid score output fields.
- Extension packaging scripts: `scripts/package_extension.py`, `package_extension.bat`.
- Extension icons and manifest icon/action entries.
- API service scripts: `start_api.bat`, `stop_api.bat`.

### Changed
- Full test suite failures fixed (browser test de-networked to data URL, model utility no longer collected as pytest test).
- Stability hardening for control endpoints via token header.
- Accuracy stabilization with consecutive-hit threshold and less biased calibration accumulation.
- README rewritten for extension-first workflow.

### Removed
- Obsolete pytest-collected model test function naming (`test_model` -> CLI utility entry `run_model_test`).
