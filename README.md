# Quick Accentuation

Type accents the easy way in Noctalia. Hold a key, press Space, pick the accent from a small menu, and it gets typed in.

It works like PowerToys Quick Accent, but for Noctalia on Wayland.

## Plugin

| Field | Value |
| --- | --- |
| ID | `fagdev07/quick-accentuation` |
| Entries | panel: `selector`, panel: `config`, service: `helper` |

## Requirements

- `wtype` (declared in the manifest) — the only injection backend. The helper never uses `ydotool`, `dotool` or the clipboard.
- `python3` 3.11+ (declared in the manifest) — runs the small helper that listens for the key gesture.
- Your user needs read access to `/dev/input/event*` (the `input` group). The helper only reads keys, it never grabs the keyboard.
- Wayland session.

### Install the dependencies

**Arch Linux**
```sh
sudo pacman -S wtype python
sudo usermod -aG input "$USER"
```
Then log out and back in (the group change needs a new login).

**NixOS** (declarative)

Add `wtype` and `python3` to your packages, and add your user to the `input` group in your NixOS config, for example:

```nix
environment.systemPackages = with pkgs; [ wtype python3 ];

users.users.<your-user>.extraGroups = [ "input" ];
```

Rebuild/switch and log out and back in.

> If you install the plugin from the Noctalia plugin store, the helper starts automatically when the plugin loads. It will only work once `wtype`, `python3`, and the `input` group are in place. After fixing a missing dependency, reload the plugin (`noctalia msg config-reload`) or restart Noctalia.

## Usage

1. Hold a trigger key (`a e i o u n` by default) for a moment (200 ms).
2. Press `Space`. The accent menu opens in the center.
3. Press `Space` again to move to the next accent.
4. Release the key you were holding. The chosen accent is typed immediately.
5. `Escape` cancels.

The selector is a passive overlay: it never takes keyboard focus, so the app keeps every key you press and the accent lands the instant you release the trigger. The trigger press, its auto-repeats and every `Space` press are counted and deleted in the same `wtype` call that types the accent.

### Panels

Open the selector by hand (mostly useful for testing):

```sh
noctalia msg panel-toggle fagdev07/quick-accentuation:selector
```

Open the config panel to set up your own triggers and accents:

```sh
noctalia msg panel-toggle fagdev07/quick-accentuation:config
```

In the config panel you can add a trigger key, type the accents/characters you want for it (comma-separated, first one is the default), delete a row, or reset to defaults. What you see there is exactly what the selector shows.

The `helper` service has no UI. It just starts/stops the Python helper in the background.

## Settings

| Setting | Type | Default | What it does |
| --- | --- | --- | --- |
| `hold_ms` | `int` | `200` | How long you need to hold the key before the menu can open (80–2000 ms). |
| `activation_window_ms` | `int` | `650` | How long you have to press `Space` after holding the key (100–3000 ms). |
| `activator_key` | `string` | `space` | The key that opens the menu. The selector never captures keys, so every press reaches the app and is replaced by the accent. |
| `backspace_before_inject` | `bool` | `true` | Deletes the trigger press, its auto-repeats and every activator press before typing the accent. All deletions and the replacement run in one `wtype` call and are never retried. |

## IPC

```sh
noctalia msg plugin fagdev07/quick-accentuation:selector all cycle      # next accent
noctalia msg plugin fagdev07/quick-accentuation:selector all cycle 3    # jump to accent 3
noctalia msg plugin fagdev07/quick-accentuation:selector all prev       # previous accent
noctalia msg plugin fagdev07/quick-accentuation:selector all close      # close without inserting
noctalia msg plugin fagdev07/quick-accentuation:selector all status     # log index/count
```

## Notes

- No network access.
- Files written (all inside the plugin's own data folder, `~/.local/state/noctalia/plugins/data/fagdev07/quick-accentuation/`): `triggers.conf` (your triggers/accents), `helper.log` (helper event types, counts and errors; never key content), `helper.lock` (single-instance lock).
- Processes it runs: `python3 helper/quick-accentuation-daemon.py` (the gesture helper) and `wtype` (to delete the characters the gesture leaked and type the accent in one call). The helper runs as a Noctalia-owned stream, so Noctalia terminates it on reload, disable, uninstall or shutdown.
- The helper reads `/dev/input/event*` without grabbing the device, so normal typing is never blocked. Trigger presses and chosen characters are never written to logs or disk.
- The selector panel never takes keyboard focus, so it can never trap the keyboard. The helper closes it after injecting or cancelling; if the helper crashes with the menu open, the overlay is inert and disappears on the next panel open or plugin reload.
- After updating the plugin, reload/restart Noctalia so the helper restarts with the new code.

### Troubleshooting

```sh
# is the helper running?
pgrep -af quick-accentuation-daemon

# helper log
tail -f ~/.local/state/noctalia/plugins/data/fagdev07/quick-accentuation/helper.log

# Noctalia log
grep quick-accentuation ~/.cache/noctalia/noctalia.log
```

If nothing gets typed: check that `wtype` is on `PATH`, that you're on Wayland (`echo $WAYLAND_DISPLAY`), and that your user is in the `input` group (`id`).
