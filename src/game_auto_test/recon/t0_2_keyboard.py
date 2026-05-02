"""
T0.2 - Keyboard Input Verification

Objective: Verify that PostMessage WM_KEYDOWN/WM_KEYUP is received
and processed by the target game.

Tests:
- Send WM_KEYDOWN + WM_KEYUP for movement key (e.g., 'W')
- Use L0 frame differencing to detect screen change
- If PostMessage fails, test SendInput as fallback
- Measure latency: key injection -> screen change detected
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto

from game_auto_test.input.postmessage import PostMessageAdapter
from game_auto_test.input.sendinput import SendInputAdapter
from game_auto_test.perception.capture import GameCapture
from game_auto_test.perception.l0_diff import L0FrameDiffer

logger = logging.getLogger(__name__)


class InputStatus(Enum):
    WORKS = auto()
    PARTIAL = auto()
    FAILED = auto()
    UNTESTED = auto()


@dataclass
class T02Result:
    """T0.2 test result."""
    passed: bool
    postmessage_status: InputStatus = InputStatus.UNTESTED
    sendinput_status: InputStatus = InputStatus.UNTESTED
    diff_results: list[dict] = field(default_factory=list)
    latency_samples_ms: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recommendation: str = ""

    @property
    def avg_latency_ms(self) -> float:
        if self.latency_samples_ms:
            return sum(self.latency_samples_ms) / len(self.latency_samples_ms)
        return 0.0

    def summary(self) -> str:
        parts = []
        if self.postmessage_status == InputStatus.WORKS:
            parts.append("PostMessage: WORKS")
        elif self.postmessage_status == InputStatus.PARTIAL:
            parts.append("PostMessage: PARTIAL")
        else:
            parts.append(f"PostMessage: {self.postmessage_status.name}")
        parts.append(f"SendInput: {self.sendinput_status.name}")
        parts.append(f"Avg latency: {self.avg_latency_ms:.1f}ms")
        return " | ".join(parts)


def run_t02(
    hwnd: int,
    test_vk_code: int = 0x57,
    test_duration_sec: float = 3.0,
    frame_interval_sec: float = 0.1,
) -> T02Result:
    """Run T0.2 keyboard input verification."""
    result = T02Result(passed=False)

    differ = L0FrameDiffer(adaptive=True)
    capture = GameCapture(backend="mss")
    pm = PostMessageAdapter()

    logger.info("T0.2: Testing PostMessage on hwnd=0x%X", hwnd)
    logger.info("  Test key: VK 0x%02X, duration: %.1fs", test_vk_code, test_duration_sec)

    # Phase 1: Baseline capture
    logger.info("T0.2: Phase 1 - capturing baseline frames...")
    baseline_frames = []
    for i in range(20):
        frame = capture.capture(hwnd)
        if frame is not None:
            baseline_frames.append(frame)
            if i == 0:
                logger.info("  Frame size: %s", frame.shape)
        time.sleep(frame_interval_sec)

    if len(baseline_frames) < 5:
        result.errors.append("Failed to capture baseline frames")
        capture.close()
        return result

    differ.calibrate_noise_floor(baseline_frames[:10])

    # Phase 2: PostMessage test
    logger.info("T0.2: Phase 2 - PostMessage injection...")
    pre_frame = capture.capture(hwnd)
    t0 = time.perf_counter()
    pm.send_key(hwnd, test_vk_code, True, timing_profile="instant")

    hold_frames = []
    hold_end = time.time() + test_duration_sec
    while time.time() < hold_end:
        frame = capture.capture(hwnd)
        if frame is not None:
            hold_frames.append(frame)
        time.sleep(frame_interval_sec)

    pm.send_key(hwnd, test_vk_code, False, timing_profile="instant")
    t1 = time.perf_counter()

    if pre_frame is not None and hold_frames:
        max_diff = 0.0
        for frame in hold_frames:
            dr = differ.compare(frame)
            if dr.diff_area_ratio > max_diff:
                max_diff = dr.diff_area_ratio
            result.diff_results.append({
                "diff_ratio": round(dr.diff_area_ratio, 4),
                "changed": dr.changed,
                "frame_time_ms": round(dr.frame_time_ms, 1),
            })

        total_latency_ms = (t1 - t0) * 1000
        result.latency_samples_ms.append(total_latency_ms)
        logger.info("  Max diff ratio: %.4f, latency: %.1fms", max_diff, total_latency_ms)

        if max_diff > 0.01:
            result.postmessage_status = InputStatus.WORKS
            logger.info("  PostMessage: WORKS")
        elif max_diff > 0.001:
            result.postmessage_status = InputStatus.PARTIAL
            logger.info("  PostMessage: PARTIAL")
        else:
            result.postmessage_status = InputStatus.FAILED
            logger.warning("  PostMessage: FAILED")
    else:
        result.postmessage_status = InputStatus.FAILED
        result.errors.append("Failed to capture frames")

    # Phase 3: SendInput fallback
    if result.postmessage_status == InputStatus.FAILED:
        logger.info("T0.2: Phase 3 - SendInput fallback...")
        differ.reset()
        si = SendInputAdapter()

        pre_frame = capture.capture(hwnd)
        t0 = time.perf_counter()
        si.send_key(hwnd, test_vk_code, True, timing_profile="instant")
        time.sleep(test_duration_sec)
        si.send_key(hwnd, test_vk_code, False, timing_profile="instant")
        t1 = time.perf_counter()

        post_frame = capture.capture(hwnd)
        if pre_frame is not None and post_frame is not None:
            dr = differ.compare(post_frame)
            result.diff_results.append({
                "diff_ratio": round(dr.diff_area_ratio, 4),
                "changed": dr.changed,
                "method": "SendInput",
            })
            if dr.diff_area_ratio > 0.01:
                result.sendinput_status = InputStatus.WORKS
            elif dr.diff_area_ratio > 0.001:
                result.sendinput_status = InputStatus.PARTIAL
            else:
                result.sendinput_status = InputStatus.FAILED

    # Final assessment
    if result.postmessage_status == InputStatus.WORKS:
        result.passed = True
        result.recommendation = (
            "PostMessage confirmed for keyboard input. "
            "Proceed with PostMessage as primary backend."
        )
    elif result.sendinput_status == InputStatus.WORKS:
        result.passed = True
        result.recommendation = (
            "PostMessage failed, SendInput works. "
            "Accept foreground focus or test Interception Driver."
        )
    else:
        result.passed = False
        result.recommendation = (
            "Neither PostMessage nor SendInput produced detectable change. "
            "Target game likely uses DirectInput/RawInput exclusively."
        )

    capture.close()
    return result
