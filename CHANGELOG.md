# Changelog

## [0.3.0] - 2026-12-05

### Added
- Selector panel (`fagdev07/quick-accentuation:selector`): centered accent menu.
- Config panel (`fagdev07/quick-accentuation:config`): add triggers, set accent options, delete/reset.
- Helper service (`fagdev07/quick-accentuation:helper`): auto-start/stop of the Python helper.
- Single-instance lock and helper log.
- Workshop packaging: README (template-compliant), CHANGELOG, `thumbnail.webp`, English `translations/en.json`.

### Fixed
- Multi-byte corruption on save (ASCII-safe `\uXXXX` escapes).
- Bar widget leftovers removed.

### Notes
- No network access.
- No `EVIOCGRAB`: reads `/dev/input` without grabbing.
- Panel instead of layer: Escape/outside click always close it.

## [0.2.0] - 2026-12-04
- Strict activation window, latch, repeat filtering.

## [0.1.0] - 2026-12-02
- First working version of the gesture + injection.
