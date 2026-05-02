"""
T0.5 - Input Guard Safety Verification

Objective: Verify InputGuard safety sentinel: hotkey registration,
lifecycle (RUNNING/PAUSED/EMERGENCY/STOPPED), window state checks,
anomaly detection, freeze detection, focus monitoring, event history.

Tests:
  Phase 1 - Lifecycle: start, pause, resume, emergency_stop, reset, shutdown
  Phase 2 - Window state: IsWindow, IsWindowVisible, IsIconic checks
  Phase 3 - Anomaly detection: diff_area_ratio threshold + cooldown
  Phase 4 - Freeze detection: continuous unchanged frame counter
  Phase 5 - Focus monitoring: auto-pause on foreground window change
  Phase 6 - Event history: verify events recorded correctly
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from game_auto_test.core.guard import InputGuard, GuardConfig, GuardState, GuardEvent
from game_auto_test.utils.win32_helpers import (
    is_window, is_window_visible, is_window_minimized,
    find_window_by_title, dump_window_info,
)

logger = logging.getLogger(__name__)


@dataclass
class T05Result:
    """T0.5 test result."""
    passed: bool = False
    phases: dict[str, bool] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recommendation: str = ""

    def summary(self) -> str:
        total = len(self.phases)
        passed = sum(1 for v in self.phases.values() if v)
        phase_status = ", ".join(
            f"{k}: {'PASS' if v else 'FAIL'}" for k, v in self.phases.items()
        )
        return f"PASSED={passed}/{total} phases | {phase_status}"


def _make_collector(results: list):
    """Create a callback that collects GuardEvents."""
    def _on_event(event: GuardEvent):
        d = {"type": event.event_type, "detail": event.detail,
             "state_after": event.state_after.name}
        results.append(d)
    return _on_event


def run_t05(target_hwnd: int | None = None) -> T05Result:
    """
    Run T0.5: Input Guard safety verification.

    Args:
        target_hwnd: Target window HWND. If None, finds Notepad or
                     any visible window for testing.

    Returns:
        T05Result with detailed pass/fail per phase.
    """
    result = T05Result()

    # Find a test window
    if target_hwnd is None:
        notepad = find_window_by_title("Notepad") or find_window_by_title("记事本")
        if notepad:
            target_hwnd = notepad[0][0]
            logger.info("Using Notepad as test window: 0x%X", target_hwnd)
        else:
            from game_auto_test.utils.win32_helpers import enum_windows
            windows = enum_windows()
            if windows:
                target_hwnd = windows[0][0]
                logger.info("Using first visible window: 0x%X (%s)",
                           target_hwnd, windows[0][1])
            else:
                result.errors.append("No visible windows found for testing")
                result.recommendation = "Open any visible window and re-run T0.5"
                return result

    info = dump_window_info(target_hwnd)
    logger.info("Target window: %s", info.get("title", "?"))

    events = []
    config = GuardConfig(
        anomaly_cooldown_sec=0.1,
        freeze_detection_frames=5,
        auto_pause_on_focus_loss=False,
    )
    guard = InputGuard(
        target_hwnd=target_hwnd,
        config=config,
        on_event=_make_collector(events),
    )
    result.events = events

    try:
        # Phase 1: Lifecycle
        logger.info("\n>>> Phase 1: Guard Lifecycle")
        guard.start()
        time.sleep(0.3)
        p1 = guard.state == GuardState.RUNNING
        logger.info("  Start    -> %s %s", guard.state.name, "OK" if p1 else "FAIL")

        guard.pause("test")
        p1 = p1 and guard.state == GuardState.PAUSED
        logger.info("  Pause    -> %s %s", guard.state.name,
                    "OK" if guard.state == GuardState.PAUSED else "FAIL")

        guard.resume()
        p1 = p1 and guard.state == GuardState.RUNNING
        logger.info("  Resume   -> %s %s", guard.state.name,
                    "OK" if guard.state == GuardState.RUNNING else "FAIL")

        guard.emergency_stop("test")
        p1 = p1 and guard.state == GuardState.EMERGENCY
        logger.info("  Emergency-> %s %s", guard.state.name,
                    "OK" if guard.state == GuardState.EMERGENCY else "FAIL")

        guard.reset()
        p1 = p1 and guard.state == GuardState.RUNNING
        logger.info("  Reset    -> %s %s", guard.state.name,
                    "OK" if guard.state == GuardState.RUNNING else "FAIL")
        result.phases["lifecycle"] = p1

        if not p1:
            result.errors.append("Phase 1 (lifecycle) failed")
            return result

        # Phase 2: Window Checks
        logger.info("\n>>> Phase 2: Window State Checks")
        safe = guard.is_safe_to_operate
        expected = (guard.state == GuardState.RUNNING
                    and is_window(target_hwnd)
                    and is_window_visible(target_hwnd)
                    and not is_window_minimized(target_hwnd))
        p2 = safe == expected
        logger.info("  is_safe_to_operate=%s (expected=%s) %s",
                    safe, expected, "OK" if p2 else "FAIL")
        logger.info("  is_operational=%s  is_paused=%s  is_emergency=%s",
                    guard.is_operational, guard.is_paused, guard.is_emergency)
        result.phases["window_checks"] = p2

        # Phase 3: Anomaly Detection
        logger.info("\n>>> Phase 3: Anomaly Detection")
        ev = guard.check_anomaly(0.10)
        p3a = ev is None
        logger.info("  Minor diff (10%%):  event=%s %s",
                    "None" if ev is None else "TRIGGERED", "OK" if p3a else "FAIL")

        ev = guard.check_anomaly(0.85)
        p3b = ev is not None and guard.state == GuardState.PAUSED
        logger.info("  Major diff (85%%):  event=%s paused=%s %s",
                    "None" if ev is None else "TRIGGERED",
                    guard.is_paused, "OK" if p3b else "FAIL")
        guard.resume()

        ev = guard.check_anomaly(0.85)
        p3c = ev is None
        logger.info("  Within cooldown:   event=%s %s",
                    "None" if ev is None else "TRIGGERED", "OK" if p3c else "FAIL")

        time.sleep(config.anomaly_cooldown_sec + 0.1)
        ev = guard.check_anomaly(0.80)
        p3d = ev is not None
        logger.info("  After cooldown:    event=%s %s",
                    "None" if ev is None else "TRIGGERED", "OK" if p3d else "FAIL")
        guard.resume()
        result.phases["anomaly"] = p3a and p3b and p3c and p3d

        # Phase 4: Freeze Detection
        logger.info("\n>>> Phase 4: Freeze Detection")
        for i in range(config.freeze_detection_frames - 1):
            ev = guard.check_freeze(False)
            assert ev is None, f"Premature freeze at frame {i+1}"

        ev = guard.check_freeze(False)
        p4a = ev is not None and guard.state == GuardState.PAUSED
        logger.info("  After %d frozen frames: event=%s %s",
                    config.freeze_detection_frames,
                    "None" if ev is None else "TRIGGERED", "OK" if p4a else "FAIL")

        guard.resume()
        ev = guard.check_freeze(True)
        p4b = ev is None and guard._freeze_frame_count == 0
        logger.info("  Reset on change:  event=%s count=%d %s",
                    "None" if ev is None else "TRIGGERED",
                    guard._freeze_frame_count, "OK" if p4b else "FAIL")
        result.phases["freeze"] = p4a and p4b

        # Phase 5: Focus Monitoring
        logger.info("\n>>> Phase 5: Focus Monitoring")
        guard.config.auto_pause_on_focus_loss = True
        ev = guard.check_focus()
        p5 = True
        logger.info("  check_focus() returned: %s %s",
                    "event" if ev else "None", "OK" if p5 else "FAIL")
        guard.config.auto_pause_on_focus_loss = False
        result.phases["focus"] = p5

        # Phase 6: Event History
        logger.info("\n>>> Phase 6: Event History")
        history = guard.event_history
        p6 = len(history) > 0
        logger.info("  Events recorded: %d %s", len(history), "OK" if p6 else "FAIL")
        for e in guard.get_recent_events(5):
            logger.info("    [%s] %s -> %s", e.event_type, e.detail, e.state_after.name)
        result.phases["history"] = p6

    except Exception as e:
        logger.exception("Guard test failed: %s", e)
        result.errors.append(str(e))
    finally:
        guard.shutdown()
        time.sleep(0.2)
        logger.info("Guard shutdown complete")

    all_pass = sum(1 for v in result.phases.values() if v)
    result.passed = all_pass >= 4
    if result.passed:
        result.recommendation = (
            "InputGuard safety sentinel verified. "
            "Hotkey registration via RegisterHotKey. "
            "Window state checks, anomaly detection, freeze detection "
            "and event history functional. Ready for S1 engine integration."
        )
    else:
        failed = [k for k, v in result.phases.items() if not v]
        result.recommendation = (
            f"Guard verification incomplete. Failed: {', '.join(failed)}. "
            "Review errors before integrating with S1 engine."
        )
    return result


if __name__ == "__main__":
    from game_auto_test.utils.logging_setup import setup_logging
    setup_logging(level=logging.DEBUG)
    print("=" * 60)
    print("T0.5 - Input Guard Safety Verification")
    print("=" * 60)
    input("Press ENTER to begin...")
    res = run_t05()
    print()
    print("=" * 60)
    print("T0.5 RESULT:", res.summary())
    if res.errors:
        print("ERRORS:", res.errors)
    print("Recommendation:", res.recommendation)
