"""Unit tests for InputGuard safety sentinel."""
import pytest
import time

from game_auto_test.core.guard import (
    InputGuard, GuardConfig, GuardState, GuardEvent,
)

FAKE_HWND = 0x12345678


def _relaxed_config():
    """Config that skips real Win32 window checks."""
    return GuardConfig(
        require_window_exists=False,
        require_window_visible=False,
        require_not_minimized=False,
    )


class TestGuardLifecycle:
    """Test guard state transitions."""

    def test_initial_state(self):
        guard = InputGuard(FAKE_HWND)
        assert guard.state == GuardState.STOPPED
        assert guard.is_operational is False
        assert guard.is_safe_to_operate is False

    def test_pause_resume(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        assert guard.state == GuardState.RUNNING
        assert guard.is_safe_to_operate is True

        guard.pause()
        assert guard.state == GuardState.PAUSED
        assert guard.is_paused is True
        assert guard.is_operational is True
        assert guard.is_safe_to_operate is False

        guard.resume()
        assert guard.state == GuardState.RUNNING
        assert guard.is_paused is False
        assert guard.is_safe_to_operate is True

    def test_emergency_stop_from_running(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        guard.emergency_stop("test")
        assert guard.state == GuardState.EMERGENCY
        assert guard.is_emergency is True
        assert guard.is_operational is True

    def test_emergency_reset(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.EMERGENCY
        guard.reset()
        assert guard.state == GuardState.RUNNING

    def test_pause_ignored_when_not_running(self):
        guard = InputGuard(FAKE_HWND)
        guard._state = GuardState.STOPPED
        guard.pause()
        assert guard.state == GuardState.STOPPED

    def test_emergency_from_paused(self):
        guard = InputGuard(FAKE_HWND)
        guard._state = GuardState.PAUSED
        guard.emergency_stop("test")
        assert guard.state == GuardState.EMERGENCY

    def test_shutdown(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        guard.shutdown()
        assert guard.state == GuardState.STOPPED


class TestGuardAnomaly:
    """Test anomaly detection: threshold, cooldown."""

    def test_below_threshold_no_event(self):
        guard = InputGuard(FAKE_HWND)
        ev = guard.check_anomaly(0.10)
        assert ev is None

    def test_above_threshold_triggers_pause(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        ev = guard.check_anomaly(0.90)
        assert ev is not None
        assert ev.event_type == "anomaly"
        assert guard.state == GuardState.PAUSED

    def test_cooldown_suppresses_repeat(self):
        guard = InputGuard(FAKE_HWND, config=GuardConfig(
            anomaly_cooldown_sec=0.5, **vars(_relaxed_config())))
        guard._state = GuardState.RUNNING
        guard.check_anomaly(0.85)
        guard.resume()
        ev = guard.check_anomaly(0.85)
        assert ev is None

    def test_cooldown_expires(self):
        guard = InputGuard(FAKE_HWND, config=GuardConfig(
            anomaly_cooldown_sec=0.05, **vars(_relaxed_config())))
        guard._state = GuardState.RUNNING
        guard.check_anomaly(0.85)
        guard.resume()
        time.sleep(0.15)
        ev = guard.check_anomaly(0.80)
        assert ev is not None


class TestGuardFreeze:
    """Test freeze detection."""

    def test_freeze_triggers_after_threshold(self):
        guard = InputGuard(FAKE_HWND, config=GuardConfig(
            freeze_detection_frames=5, **vars(_relaxed_config())))
        guard._state = GuardState.RUNNING
        for i in range(4):
            ev = guard.check_freeze(False)
            assert ev is None, f"Premature freeze at frame {i+1}"
        ev = guard.check_freeze(False)
        assert ev is not None
        assert ev.event_type == "freeze"
        assert guard.state == GuardState.PAUSED

    def test_changed_frame_resets_counter(self):
        guard = InputGuard(FAKE_HWND, config=GuardConfig(
            freeze_detection_frames=5, **vars(_relaxed_config())))
        guard._state = GuardState.RUNNING
        for _ in range(3):
            guard.check_freeze(False)
        guard.check_freeze(True)
        assert guard._freeze_frame_count == 0


class TestGuardEvents:
    """Test event callback and history."""

    def test_callback_fires_on_pause(self):
        events = []
        guard = InputGuard(FAKE_HWND, on_event=lambda e: events.append(e),
                        config=_relaxed_config())
        guard._state = GuardState.RUNNING
        guard.pause("test pause")
        assert len(events) == 1
        assert events[0].event_type == "paused"

    def test_event_history_recorded(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        guard.pause("a")
        guard.resume()
        guard.pause("b")
        assert len(guard.event_history) >= 3

    def test_get_recent_events(self):
        guard = InputGuard(FAKE_HWND, config=_relaxed_config())
        guard._state = GuardState.RUNNING
        guard.pause("a")
        guard.resume()
        guard.pause("b")
        recent = guard.get_recent_events(2)
        assert len(recent) == 2
        assert recent[-1].detail == "b"


class TestGuardConfig:
    """Test GuardConfig."""

    def test_defaults(self):
        cfg = GuardConfig()
        assert cfg.hotkey_emergency_stop == 0x1B
        assert cfg.hotkey_pause_resume == 0x50
        assert cfg.freeze_detection_frames == 30
        assert cfg.anomaly_diff_ratio == 0.70

    def test_custom_config(self):
        cfg = GuardConfig(freeze_detection_frames=10, anomaly_diff_ratio=0.50)
        assert cfg.freeze_detection_frames == 10


class TestGuardFocus:
    """Test focus monitoring."""

    def test_check_focus_requires_auto_pause(self):
        guard = InputGuard(FAKE_HWND,
                        config=GuardConfig(auto_pause_on_focus_loss=False,
                                          **vars(_relaxed_config())))
        guard._state = GuardState.RUNNING
        ev = guard.check_focus()
        assert ev is None

    def test_register_hotkeys_compat(self):
        guard = InputGuard(FAKE_HWND)
        assert guard.register_hotkeys() is True
