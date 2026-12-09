# Changelog

## [0.3.1] - 2026-12-09

### Fixed
- Helper logs no longer contain trigger or chosen characters (event types/counts only).
- Backspaces are sent only after the panel acked open and closed; the deletion and replacement run in one `wtype` call and are never retried.
- The helper is a `noctalia.runStream` child, so Noctalia stops it on reload/disable/uninstall/shutdown; removed `pkill` and process matching.
- All helper/log paths are shell-quoted, and `exec` makes python the direct stream child.
- Shipped accent defaults are embedded in the daemon, so a missing `variants.json` cannot break a fresh install.
- Removed the silent `ydotool`/`dotool`/clipboard fallbacks; `wtype` is the only injection backend.
- Unplugged input devices are dropped instead of spinning `select()` at 100% CPU.
- The config panel saves one whole UTF-8 trigger character instead of truncating a multi-byte one.
- Missing keyboard permissions now show a notification instead of only a log line.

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
