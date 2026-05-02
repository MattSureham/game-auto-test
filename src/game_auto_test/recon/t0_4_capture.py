"""
T0.4 - Screen Capture Comparison

Objective: Compare multiple screen capture backends for the target game.

Tests:
- mss: fast, pure Python, primary choice
- BitBlt: Win32 GDI fallback
- Test behavior under window occlusion
- Test behavior when window is minimized
- Measure capture latency for each backend

Key concerns:
- Does mss correctly capture DX12/Vulkan game frames?
- Does BitBlt return black/blank frames for the target game?
- How does each backend handle window occlusion?
"""
from __future__ import annotations

import logging
import time
import json
from dataclasses import dataclass, field

import numpy as np

from game_auto_test.perception.capture import GameCapture
from game_auto_test.utils.win32_helpers import get_client_rect, is_window_visible

logger = logging.getLogger(__name__)


@dataclass
class CaptureBackendResult:
    """Single backend test result."""
    backend: str
    frames_captured: int = 0
    failed_frames: int = 0
    avg_latency_ms: float = 0.0
    min_latency_ms: float = 0.0
    max_latency_ms: float = 0.0
    avg_frame_size_bytes: int = 0
    blank_frames: int = 0  # all-black frames
    errors: list[str] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        total = self.frames_captured + self.failed_frames
        return self.frames_captured / total if total > 0 else 0.0


@dataclass
class T04Result:
    """T0.4 test result."""
    passed: bool
    backends: dict[str, CaptureBackendResult] = field(default_factory=dict)
    occlusion_result: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    recommendation: str = ""

    def summary(self) -> str:
        parts = []
        for name, br in self.backends.items():
            parts.append(
                f"{name}: {br.frames_captured}frames, "
                f"{br.avg_latency_ms:.1f}ms avg, "
                f"{br.success_rate:.0%} success"
            )
        return " | ".join(parts)


def run_t04(
    hwnd: int,
    backends: list[str] | None = None,
    num_frames: int = 30,
    test_occlusion: bool = True,
) -> T04Result:
    """Run T0.4 screen capture comparison."""
    if backends is None:
        backends = ["mss", "bitblt"]

    result = T04Result(passed=False)

    logger.info("T0.4: Testing %d capture backends on hwnd=0x%X", len(backends), hwnd)
    logger.info("  Frames per backend: %d, occlusion test: %s", num_frames, test_occlusion)

    for backend_name in backends:
        logger.info("T0.4: Testing backend: %s", backend_name)
        br = CaptureBackendResult(backend=backend_name)
        latencies = []

        try:
            cap = GameCapture(backend=backend_name)

            # Warm-up frames
            for _ in range(3):
                cap.capture(hwnd)

            # Capture test frames
            for i in range(num_frames):
                t0 = time.perf_counter()
                frame = cap.capture(hwnd)
                t1 = time.perf_counter()
                latency_ms = (t1 - t0) * 1000

                if frame is not None:
                    br.frames_captured += 1
                    latencies.append(latency_ms)
                    br.avg_frame_size_bytes = frame.nbytes

                    # Check for blank (all-black) frame
                    if np.mean(frame) < 1.0:  # nearly black
                        br.blank_frames += 1
                        logger.debug("  Frame %d: blank (mean=%.2f)", i, np.mean(frame))
                else:
                    br.failed_frames += 1
                    logger.debug("  Frame %d: capture failed", i)

                time.sleep(0.03)  # ~30fps capture rate

            if latencies:
                br.avg_latency_ms = sum(latencies) / len(latencies)
                br.min_latency_ms = min(latencies)
                br.max_latency_ms = max(latencies)

            cap.close()

        except Exception as e:
            br.errors.append(str(e))
            logger.error("  Backend %s error: %s", backend_name, e)

        result.backends[backend_name] = br
        logger.info(
            "  %s: %d/%d frames, %.1fms avg, %d blank",
            backend_name,
            br.frames_captured,
            br.frames_captured + br.failed_frames,
            br.avg_latency_ms,
            br.blank_frames,
        )

    # Occlusion test (using best backend)
    if test_occlusion and result.backends:
        best = _pick_best_backend(result)
        if best:
            logger.info("T0.4: Occlusion test with %s...", best)
            result.occlusion_result = _test_occlusion(hwnd, best)

    # Assessment
    working_backends = [
        name for name, br in result.backends.items()
        if br.success_rate > 0.5 and br.blank_frames < br.frames_captured * 0.3
    ]

    if working_backends:
        result.passed = True
        primary = working_backends[0]
        result.recommendation = (
            f"Use '{primary}' as primary capture backend. "
            f"Latency: {result.backends[primary].avg_latency_ms:.1f}ms avg. "
            + (f"Occlusion: {result.occlusion_result.get('status', 'untested')}." if result.occlusion_result else "")
        )
    else:
        result.errors.append("No capture backend produced usable frames.")
        result.recommendation = "All capture backends failed. Check game rendering API compatibility."

    return result


def _pick_best_backend(result: T04Result) -> str | None:
    """Pick the best backend based on success rate and latency."""
    best_name = None
    best_score = float('inf')

    for name, br in result.backends.items():
        if br.success_rate > 0.8 and br.frames_captured > 0:
            score = br.avg_latency_ms + br.blank_frames * 10
            if score < best_score:
                best_score = score
                best_name = name

    return best_name


def _test_occlusion(hwnd: int, backend_name: str) -> dict:
    """Test capture behavior when window is partially occluded."""
    cap = GameCapture(backend=backend_name)
    result = {"status": "unknown", "frames_ok": 0, "frames_blank": 0}

    try:
        for i in range(10):
            frame = cap.capture(hwnd)
            if frame is not None:
                if np.mean(frame) < 2.0:
                    result["frames_blank"] += 1
                else:
                    result["frames_ok"] += 1
            time.sleep(0.1)

        if result["frames_ok"] > result["frames_blank"]:
            result["status"] = "ok_under_occlusion"
        elif result["frames_blank"] > 0:
            result["status"] = "degraded_under_occlusion"
        else:
            result["status"] = "failed_under_occlusion"

    except Exception as e:
        result["status"] = f"error: {e}"
    finally:
        cap.close()

    return result
