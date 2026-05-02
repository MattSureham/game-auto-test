"""
T0.3 - Mouse Input Verification

Objective: Verify that PostMessage mouse events are received by the target game.

Tests:
- Send WM_LBUTTONDOWN + WM_LBUTTONUP to window center
- Verify client coordinate conversion (ScreenToClient)
- Test if click produces any visual response (via L0 diff)
- Compare PostMessage vs SendInput for mouse

Key concern: WM_MOUSEMOVE via PostMessage requires client coordinates.
Some games ignore mouse messages without focus.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto

from game_auto_test.input.postmessage import PostMessageAdapter
from game_auto_test.perception.capture import GameCapture
from game_auto_test.perception.l0_diff import L0FrameDiffer
from game_auto_test.utils.win32_helpers import get_client_rect, client_to_screen

logger = logging.getLogger(__name__)


class MouseStatus(Enum):
    WORKS = auto()
    PARTIAL = auto()
    FAILED = auto()
    UNTESTED = auto()


@dataclass
class T03Result:
    """T0.3 test result."""
    passed: bool
    click_status: MouseStatus = MouseStatus.UNTESTED
    move_status: MouseStatus = MouseStatus.UNTESTED
    diff_results: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recommendation: str = ""

    def summary(self) -> str:
        return (
            f"Click: {self.click_status.name}, "
            f"Move: {self.move_status.name}"
        )


def run_t03(hwnd: int, click_count: int = 3) -> T03Result:
    """Run T0.3 mouse input verification."""
    result = T03Result(passed=False)
    differ = L0FrameDiffer(adaptive=True)
    capture = GameCapture(backend="mss")
    pm = PostMessageAdapter()

    # Get window center in client coordinates
    client_size = get_client_rect(hwnd)
    if not client_size:
        result.errors.append("Failed to get client rect")
        capture.close()
        return result

    cx, cy = client_size[0] // 2, client_size[1] // 2
    logger.info("T0.3: Window client size: %dx%d, center: (%d, %d)", client_size[0], client_size[1], cx, cy)

    # Verify coordinate conversion
    screen_pos = client_to_screen(hwnd, cx, cy)
    if screen_pos:
        logger.info("  Client center -> Screen: (%d, %d)", screen_pos[0], screen_pos[1])

    # Test 1: Click detection
    logger.info("T0.3: Testing mouse click at client (%d, %d)...", cx, cy)

    # Baseline
    baseline_frames = []
    for _ in range(10):
        frame = capture.capture(hwnd)
        if frame is not None:
            baseline_frames.append(frame)
        time.sleep(0.1)

    if baseline_frames:
        differ.calibrate_noise_floor(baseline_frames)

    max_diff = 0.0
    for i in range(click_count):
        pre_frame = capture.capture(hwnd)

        pm.send_mouse_click(hwnd, cx, cy, "left", True, timing_profile="instant")
        time.sleep(0.05)
        pm.send_mouse_click(hwnd, cx, cy, "left", False, timing_profile="instant")

        time.sleep(0.2)
        post_frame = capture.capture(hwnd)

        if pre_frame is not None and post_frame is not None:
            dr = differ.compare(post_frame)
            if dr.diff_area_ratio > max_diff:
                max_diff = dr.diff_area_ratio
            result.diff_results.append({
                "click": i + 1,
                "diff_ratio": round(dr.diff_area_ratio, 4),
                "changed": dr.changed,
            })

        time.sleep(0.3)

    logger.info("  Max diff from clicks: %.4f", max_diff)

    if max_diff > 0.01:
        result.click_status = MouseStatus.WORKS
    elif max_diff > 0.001:
        result.click_status = MouseStatus.PARTIAL
    else:
        result.click_status = MouseStatus.FAILED

    # Test 2: Mouse move
    logger.info("T0.3: Testing mouse move...")
    differ.reset()
    pre_frame = capture.capture(hwnd)

    # Move mouse across the window
    for step in range(5):
        mx = int(cx * (0.3 + 0.4 * step / 4))
        my = int(cy * (0.3 + 0.4 * step / 4))
        pm.send_mouse_move(hwnd, mx, my, timing_profile="instant")
        time.sleep(0.05)

    post_frame = capture.capture(hwnd)
    if pre_frame is not None and post_frame is not None:
        dr = differ.compare(post_frame)
        result.move_status = MouseStatus.WORKS if dr.changed else MouseStatus.FAILED

    # Assessment
    if result.click_status == MouseStatus.WORKS:
        result.passed = True
        result.recommendation = "Mouse click via PostMessage confirmed."
    elif result.click_status == MouseStatus.PARTIAL:
        result.passed = True
        result.recommendation = "Mouse click partially working. May need SendInput for mouse."
    else:
        result.recommendation = "Mouse input not detected. Test with SendInput or Interception."

    capture.close()
    return result
