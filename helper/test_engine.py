#!/usr/bin/env python3
"""Unit tests for the Quick Accentuation gesture engine.

Run with:  python3 -m unittest discover -s helper -p 'test_*.py' -v
"""

from __future__ import annotations

import importlib.util
import json
import fcntl
import os
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent / "quick-accentuation-daemon.py"
spec = importlib.util.spec_from_file_location("quick_accentuation_daemon", MODULE_PATH)
assert spec and spec.loader
daemon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = daemon
spec.loader.exec_module(daemon)

KEY_A = daemon.CHAR_TO_CODE["a"]
KEY_E = daemon.CHAR_TO_CODE["e"]
KEY_B = daemon.CHAR_TO_CODE["b"]
KEY_Z = daemon.CHAR_TO_CODE["z"]
KEY_SPACE = daemon.KEY_SPACE
KEY_ESC = daemon.KEY_ESC
KEY_SHIFT = daemon.KEY_LEFTSHIFT
DOWN = daemon.KEY_DOWN
UP = daemon.KEY_UP
REPEAT = daemon.KEY_REPEAT


class FakeSink:
    def __init__(self, ack_open=True, ack_close=True):
        self.actions: list[tuple] = []
        self.logs: list[str] = []
        self.panel_state = ""
        # Models the panel process writing panel-state in onOpen/onClose.
        self.ack_open = ack_open
        self.ack_close = ack_close

    def open_panel(self, trigger, variants, index):
        self.actions.append(("open", trigger, list(variants), index))
        self.panel_state = "opening"

    def cycle_panel(self, index):
        self.actions.append(("cycle", index))

    def close_panel(self):
        self.actions.append(("close",))

    def wait_panel_state(self, value, timeout_s):
        if self.panel_state == value:
            return True
        if value == "open" and self.ack_open:
            self.panel_state = "open"
            return True
        if value == "closed" and self.ack_close:
            self.panel_state = "closed"
            return True
        return False

    def inject(self, text, backspaces):
        self.actions.append(("inject", text, backspaces))

    def read_panel_state(self):
        return self.panel_state

    def write_panel_state(self, value):
        self.panel_state = value

    def log(self, msg):
        self.logs.append(msg)

    def kinds(self):
        return [action[0] for action in self.actions]


def make_engine(hold_ms=350, window_ms=650, variants=None, triggers=("a", "e")):
    settings = daemon.Settings(
        hold_ms=hold_ms,
        window_ms=window_ms,
        triggers=tuple(triggers),
        variants={"a": ["à", "á", "â"], "e": ["è", "é"]} if variants is None else variants,
        backspace=True,
        focus_delay_ms=0,
    )
    sink = FakeSink()
    return daemon.Engine(settings, sink), sink


def press(engine, code, now):
    engine.on_key(code, DOWN, now)


def release(engine, code, now):
    engine.on_key(code, UP, now)


class TextApp:
    """Models what the focused application receives, including the first
    Space leak (the daemon is non-grabbing, so that keydown reaches the app
    before the panel can open)."""

    def __init__(self):
        self.buffer = ""

    def type_text(self, text):
        self.buffer += text

    def backspace(self, count):
        if count > 0:
            self.buffer = self.buffer[:-count]

    def apply_injection(self, text, backspaces):
        self.backspace(backspaces)
        self.type_text(text)


class FakeSinkWithApp(FakeSink):
    def __init__(self, app):
        super().__init__()
        self.app = app

    def inject(self, text, backspaces):
        super().inject(text, backspaces)
        self.app.apply_injection(text, backspaces)


class TextReplacementTests(unittest.TestCase):
    def test_accent_replaces_original_letter_and_leaked_space(self):
        app = TextApp()
        settings = daemon.Settings(
            hold_ms=350,
            window_ms=650,
            triggers=("a",),
            variants={"a": ["à", "á", "â"]},
            backspace=True,
            focus_delay_ms=0,
        )
        sink = FakeSinkWithApp(app)
        engine = daemon.Engine(settings, sink)

        app.type_text("a")  # trigger keydown reaches the app
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        app.type_text(" ")  # first Space leaks before the panel opens
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        press(engine, KEY_SPACE, 0.50)  # captured by the panel, no app space
        release(engine, KEY_A, 0.60)

        self.assertEqual(app.buffer, "á")

    def test_uppercase_accent_replaces_uppercase_letter(self):
        app = TextApp()
        settings = daemon.Settings(
            hold_ms=350,
            window_ms=650,
            triggers=("a",),
            variants={"a": ["à", "á"]},
            backspace=True,
            focus_delay_ms=0,
        )
        sink = FakeSinkWithApp(app)
        engine = daemon.Engine(settings, sink)

        press(engine, KEY_SHIFT, 0.0)
        app.type_text("A")
        press(engine, KEY_A, 0.01)
        release(engine, KEY_SHIFT, 0.02)
        engine.tick(0.36)
        app.type_text(" ")
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)

        self.assertEqual(app.buffer, "À")

    def test_repeats_leave_extra_chars_but_never_delete_word(self):
        app = TextApp()
        settings = daemon.Settings(
            hold_ms=350,
            window_ms=650,
            triggers=("a",),
            variants={"a": ["à"]},
            backspace=True,
            focus_delay_ms=0,
        )
        sink = FakeSinkWithApp(app)
        engine = daemon.Engine(settings, sink)

        # "hol" already typed, then user holds 'a' and gets auto-repeats.
        app.type_text("hol")
        app.type_text("a")
        press(engine, KEY_A, 0.0)
        app.type_text("a")
        engine.on_key(KEY_A, REPEAT, 0.10)
        app.type_text("a")
        engine.on_key(KEY_A, REPEAT, 0.20)
        engine.tick(0.36)
        app.type_text(" ")
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)

        # Only leaked space + last trigger char replaced. Extra repeat chars
        # remain, but the word prefix "hol" must be untouched.
        self.assertEqual(app.buffer, "holaaà")


class GestureTests(unittest.TestCase):
    def test_hold_space_release_injects_first_variant(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)  # HOLD OK -> ARMED
        press(engine, KEY_SPACE, 0.40)
        self.assertEqual(sink.kinds(), ["open"])
        self.assertEqual(sink.actions[0], ("open", "a", ["à", "á", "â"], 1))
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.60)

        self.assertEqual(sink.kinds(), ["open", "close", "inject"])
        self.assertEqual(sink.actions[-1], ("inject", "à", 2))
        self.assertEqual(engine.state, engine.IDLE)

    def test_cycle_uses_authoritative_index(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        press(engine, KEY_SPACE, 0.50)
        press(engine, KEY_SPACE, 0.60)
        self.assertEqual([a for a in sink.actions if a[0] == "cycle"], [("cycle", 2), ("cycle", 3)])

        sink.panel_state = "open"
        engine.tick(0.61)
        release(engine, KEY_A, 0.70)
        self.assertEqual(sink.actions[-1], ("inject", "â", 2))

    def test_cycle_wraps_to_first(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)  # open, index 0
        for i in range(3):
            press(engine, KEY_SPACE, 0.50 + i * 0.01)  # 1, 2, 0
        cycles = [a for a in sink.actions if a[0] == "cycle"]
        self.assertEqual(cycles, [("cycle", 2), ("cycle", 3), ("cycle", 1)])

    def test_space_before_hold_cancels_and_cannot_reactivate(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        press(engine, KEY_SPACE, 0.10)  # too early
        self.assertEqual(engine.state, engine.LATCH)
        engine.tick(0.50)
        press(engine, KEY_SPACE, 0.60)  # repeated space must not arm
        press(engine, KEY_SPACE, 0.70)
        self.assertNotIn("open", sink.kinds())
        release(engine, KEY_A, 0.80)
        self.assertEqual(engine.state, engine.IDLE)

    def test_space_after_window_cancels_and_cannot_reactivate(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)  # ARMED at 0.36
        engine.tick(1.02)  # window (0.65s) expired -> LATCH
        press(engine, KEY_SPACE, 1.03)
        press(engine, KEY_SPACE, 1.20)
        self.assertNotIn("open", sink.kinds())
        release(engine, KEY_A, 1.30)
        self.assertEqual(engine.state, engine.IDLE)

        # A brand-new gesture still works.
        press(engine, KEY_A, 2.00)
        engine.tick(2.36)
        press(engine, KEY_SPACE, 2.40)
        self.assertIn("open", sink.kinds())

    def test_first_space_exactly_at_window_boundary_is_allowed(self):
        engine, sink = make_engine(hold_ms=350, window_ms=650)
        press(engine, KEY_A, 0.0)
        engine.tick(0.35)  # ARMED at 0.35
        press(engine, KEY_SPACE, 1.00)  # exactly 650ms later
        self.assertIn("open", sink.kinds())

    def test_trigger_released_without_space_does_nothing(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        release(engine, KEY_A, 0.50)
        self.assertEqual(sink.actions, [])
        self.assertEqual(engine.state, engine.IDLE)

    def test_quick_tap_does_nothing(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        release(engine, KEY_A, 0.08)
        self.assertEqual(sink.actions, [])
        self.assertEqual(engine.state, engine.IDLE)

    def test_escape_cancels_without_injection(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        press(engine, KEY_ESC, 0.50)
        self.assertEqual(engine.state, engine.LATCH)
        release(engine, KEY_A, 0.60)
        self.assertEqual(sink.kinds(), ["open", "close"])
        self.assertNotIn("inject", sink.kinds())

    def test_external_panel_close_cancels_injection(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        sink.panel_state = "closed"  # outside click / host dismissal
        engine.tick(0.42)
        self.assertEqual(engine.state, engine.IDLE)
        release(engine, KEY_A, 0.50)
        self.assertNotIn("inject", sink.kinds())

    def test_fast_release_waits_for_panel_ack_then_injects(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        # panel still says "opening": the user released immediately. The
        # engine waits for the panel's own "open" ack before injecting.
        release(engine, KEY_A, 0.41)
        self.assertEqual(sink.actions[-1], ("inject", "à", 2))

    def test_unconfirmed_panel_never_injects_or_deletes(self):
        engine, sink = make_engine()
        sink.ack_open = False
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        release(engine, KEY_A, 0.41)
        self.assertEqual(sink.kinds(), ["open", "close"])
        self.assertNotIn("inject", sink.kinds())

    def test_unconfirmed_panel_close_never_injects_or_deletes(self):
        engine, sink = make_engine()
        sink.ack_close = False
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)
        self.assertEqual(sink.kinds(), ["open", "close"])
        self.assertNotIn("inject", sink.kinds())

    def test_trigger_repeats_do_not_expand_backspace(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.on_key(KEY_A, REPEAT, 0.10)
        engine.on_key(KEY_A, REPEAT, 0.20)
        engine.tick(0.36)
        engine.on_key(KEY_A, REPEAT, 0.37)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)
        # Only the leaked space + the original trigger char are replaced.
        # Auto-repeat chars may remain in the app; deleting by an unreliable
        # evdev repeat count can eat into the previous word.
        self.assertEqual(sink.actions[-1], ("inject", "à", 2))

    def test_space_repeat_does_not_cycle(self):
        engine, sink = make_engine()
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        engine.on_key(KEY_SPACE, REPEAT, 0.41)
        engine.on_key(KEY_SPACE, REPEAT, 0.42)
        self.assertNotIn("cycle", sink.kinds())

    def test_uppercase_trigger_uses_uppercase_variants(self):
        engine, sink = make_engine()
        press(engine, KEY_SHIFT, 0.0)
        press(engine, KEY_A, 0.01)
        release(engine, KEY_SHIFT, 0.02)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        self.assertEqual(sink.actions[0], ("open", "A", ["À", "Á", "Â"], 1))
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)
        self.assertEqual(sink.actions[-1], ("inject", "À", 2))

    def test_shift_is_tracked_across_gestures(self):
        engine, sink = make_engine()
        press(engine, KEY_SHIFT, 0.0)
        release(engine, KEY_SHIFT, 0.01)
        press(engine, KEY_A, 0.02)
        engine.tick(0.40)
        press(engine, KEY_SPACE, 0.45)
        self.assertEqual(sink.actions[0][1], "a")

    def test_non_trigger_key_is_ignored(self):
        engine, sink = make_engine()
        press(engine, KEY_B, 0.0)
        engine.tick(0.50)
        press(engine, KEY_SPACE, 0.60)
        release(engine, KEY_B, 0.70)
        self.assertEqual(sink.actions, [])
        self.assertEqual(engine.state, engine.IDLE)

    def test_trigger_not_in_settings_is_ignored(self):
        engine, sink = make_engine(triggers=("e",))
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        self.assertEqual(sink.actions, [])

    def test_missing_variants_fall_back_to_base_letter(self):
        engine, sink = make_engine(variants={})
        press(engine, KEY_A, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        release(engine, KEY_A, 0.50)
        self.assertEqual(sink.actions[-1], ("inject", "a", 2))


class LoggingPrivacyTests(unittest.TestCase):
    def test_gesture_logs_never_include_key_content(self):
        # 'z' does not appear in any engine log word, so a raw containment
        # check is meaningful (unlike 'a', which appears in "ARMED", "panel"...).
        engine, sink = make_engine(triggers=("z",), variants={"z": ["ž", "ź"]})
        press(engine, KEY_Z, 0.0)
        engine.tick(0.36)
        press(engine, KEY_SPACE, 0.40)
        sink.panel_state = "open"
        engine.tick(0.41)
        press(engine, KEY_SPACE, 0.50)  # cycles to ź
        release(engine, KEY_Z, 0.60)

        joined = "\n".join(sink.logs)
        self.assertNotIn("z", joined.lower())
        self.assertNotIn("ž", joined)
        self.assertNotIn("ź", joined)
        self.assertNotIn("trigger=", joined)
        self.assertNotIn("chosen=", joined)


class InjectionTests(unittest.TestCase):
    def _sink(self):
        sink = daemon.NoctaliaSink.__new__(daemon.NoctaliaSink)
        sink.focus_delay_ms = 0
        sink.wtype = "/usr/bin/wtype"
        sink.calls = []

        def fake_run(args, timeout=2.0):
            sink.calls.append(list(args))
            return types.SimpleNamespace(returncode=0, stderr="")

        sink._run = fake_run
        return sink

    def test_inject_uses_one_wtype_call_with_both_backspaces(self):
        sink = self._sink()
        sink.inject("á", 2)
        self.assertEqual(
            sink.calls,
            [["/usr/bin/wtype", "-k", "BackSpace", "-k", "BackSpace", "--", "á"]],
        )

    def test_missing_wtype_never_deletes_or_types(self):
        sink = self._sink()
        sink.wtype = None
        sink.inject("á", 2)
        self.assertEqual(sink.calls, [])

    def test_failed_wtype_is_never_retried(self):
        sink = self._sink()
        sink._run = lambda args, timeout=2.0: (
            sink.calls.append(list(args)),
            types.SimpleNamespace(returncode=1, stderr="boom"),
        )[1]
        sink.inject("á", 2)
        self.assertEqual(len(sink.calls), 1)


class DeviceReadTests(unittest.TestCase):
    def test_pending_nothing_is_an_empty_batch(self):
        read_fd, write_fd = os.pipe()
        try:
            os.set_blocking(read_fd, False)
            self.assertEqual(daemon.read_events(read_fd), [])
        finally:
            os.close(read_fd)
            os.close(write_fd)

    def test_dead_device_is_reported_so_the_caller_can_drop_it(self):
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        try:
            self.assertIsNone(daemon.read_events(read_fd))
        finally:
            os.close(write_fd)

    def test_key_event_batch_is_decoded(self):
        read_fd, write_fd = os.pipe()
        try:
            event = struct.pack(daemon.EVENT_FMT, 0, 0, daemon.EV_KEY, KEY_A, DOWN)
            os.write(write_fd, event)
            self.assertEqual(
                daemon.read_events(read_fd),
                [(daemon.EV_KEY, KEY_A, DOWN)],
            )
        finally:
            os.close(read_fd)
            os.close(write_fd)


class SettingsTests(unittest.TestCase):
    def test_loads_plugin_settings_from_noctalia_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.toml"
            settings_path.write_text(
                "\n".join([
                    '[plugin_settings."fagdev07/quick-accentuation"]',
                    "hold_ms = 500",
                    "activation_window_ms = 900",
                    'triggers = "e,i"',
                ]),
                encoding="utf-8",
            )
            missing_config = Path(tmp) / "does-not-exist.json"
            missing_triggers = Path(tmp) / "does-not-exist.conf"
            settings = daemon.load_settings(
                settings_path=settings_path,
                config_path=missing_config,
                triggers_path=missing_triggers,
            )
            self.assertEqual(settings.hold_ms, 500)
            self.assertEqual(settings.window_ms, 900)
            self.assertEqual(settings.triggers, ("e", "i"))

    def test_helper_json_overrides_plugin_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.toml"
            settings_path.write_text(
                '[plugin_settings."fagdev07/quick-accentuation"]\nhold_ms = 500\n',
                encoding="utf-8",
            )
            config_path = Path(tmp) / "config.json"
            config_path.write_text(
                json.dumps({
                    "hold_ms": 200,
                    "activation_window_ms": 400,
                    "triggers": "a,o",
                    "focus_delay_ms": 90,
                    "backspace_before_inject": False,
                }),
                encoding="utf-8",
            )
            settings = daemon.load_settings(
                settings_path=settings_path,
                config_path=config_path,
                triggers_path=Path(tmp) / "does-not-exist.conf",
            )
            self.assertEqual(settings.hold_ms, 200)
            self.assertEqual(settings.window_ms, 400)
            self.assertEqual(settings.triggers, ("a", "o"))
            self.assertEqual(settings.focus_delay_ms, 90)
            self.assertFalse(settings.backspace)

    def test_invalid_values_are_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(
                json.dumps({"hold_ms": 1, "activation_window_ms": 999999}),
                encoding="utf-8",
            )
            settings = daemon.load_settings(
                settings_path=Path(tmp) / "missing.toml",
                config_path=config_path,
            )
            self.assertEqual(settings.hold_ms, 50)
            self.assertEqual(settings.window_ms, 10000)

    def test_triggers_conf_takes_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.toml"
            settings_path.write_text(
                '[plugin_settings."fagdev07/quick-accentuation"]\nhold_ms = 500\n',
                encoding="utf-8",
            )
            triggers_path = Path(tmp) / "triggers.conf"
            triggers_path.write_text(
                "l=!,+,|\na=\\u00e1,\\u00e0\n",
                encoding="utf-8",
            )
            settings = daemon.load_settings(
                settings_path=settings_path,
                config_path=Path(tmp) / "does-not-exist.json",
                triggers_path=triggers_path,
            )
            self.assertEqual(settings.triggers, ("l", "a"))
            self.assertEqual(settings.variants["l"], ["!", "+", "|"])
            # \\uXXXX escapes decode back to the real characters.
            self.assertEqual(settings.variants["a"], ["á", "à"])

    def test_single_instance_lock_rejects_second_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "helper.lock"
            try:
                self.assertTrue(daemon.acquire_single_instance_lock(lock_path))
                self.assertFalse(daemon.acquire_single_instance_lock(lock_path))
            finally:
                daemon.release_single_instance_lock()
            # Releasing lets a fresh holder in again.
            self.assertTrue(daemon.acquire_single_instance_lock(lock_path))
            daemon.release_single_instance_lock()

    def test_single_instance_lock_waits_out_reload_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "helper.lock"
            fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT, 0o644)
            fcntl.flock(fd, fcntl.LOCK_EX)
            released = threading.Event()

            def release_old_helper():
                time.sleep(0.1)
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
                released.set()

            thread = threading.Thread(target=release_old_helper)
            thread.start()
            try:
                self.assertTrue(
                    daemon.acquire_single_instance_lock(lock_path, timeout_s=1.0)
                )
            finally:
                daemon.release_single_instance_lock()
                thread.join()
            # The unlock can be observed by flock() a hair before set() runs.
            self.assertTrue(released.is_set())

    def test_parse_triggers_accepts_string_and_list(self):
        self.assertEqual(daemon.parse_triggers("a, e ,i"), ("a", "e", "i"))
        self.assertEqual(daemon.parse_triggers(["A", "o"]), ("a", "o"))
        self.assertIsNone(daemon.parse_triggers(""))
        self.assertIsNone(daemon.parse_triggers(123))

    def test_variants_file_is_shared_and_complete(self):
        variants = daemon.load_variants()
        self.assertIn("a", variants)
        self.assertIn("n", variants)
        self.assertGreaterEqual(len(variants["a"]), 8)

    def test_variants_fall_back_to_shipped_defaults_when_file_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            variants = daemon.load_variants(Path(tmp) / "missing.json")
        self.assertIn("a", variants)
        self.assertIn("n", variants)
        self.assertGreaterEqual(len(variants["a"]), 8)

    def test_shipped_variants_file_exists_and_matches_embedded_defaults(self):
        self.assertTrue(
            daemon.VARIANTS_PATH.is_file(),
            "variants.json must ship with the plugin",
        )
        file_data = json.loads(daemon.VARIANTS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(file_data, daemon.DEFAULT_VARIANTS)

    def test_capability_bit_reads_sysfs_words(self):
        # Low word is the last one; bit 30 lives there.
        caps = "402000007 ff803078f800d001 feffffdfffcfffff fffffffffffffffe"
        self.assertTrue(daemon._capability_bit(caps, 30))
        self.assertTrue(daemon._capability_bit(caps, 57))
        self.assertFalse(daemon._capability_bit(caps, 0))
        self.assertFalse(daemon._capability_bit("0", 30))


class PathTests(unittest.TestCase):
    def test_noctalia_state_home_respects_env(self):
        old = os.environ.get("NOCTALIA_STATE_HOME")
        try:
            os.environ["NOCTALIA_STATE_HOME"] = "/tmp/custom-noctalia"
            self.assertEqual(daemon.noctalia_state_home(), Path("/tmp/custom-noctalia"))
        finally:
            if old is None:
                os.environ.pop("NOCTALIA_STATE_HOME", None)
            else:
                os.environ["NOCTALIA_STATE_HOME"] = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
