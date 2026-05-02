"""
L0 Frame Differ - lightweight pixel-diff motion confirmation.

Purpose:
- Verify input effectiveness (press W -> did screen change?)
- Detect abnormal popups (large unexpected area changes)
- Confirm interaction completion (press F -> did pickup UI appear?)

Design constraints:
- <1ms latency (pure numpy operations, no model inference)
- Configurable threshold
- Adaptive noise floor calibration
- Grid-based change region localization
"""
from __future__ import annotations

from dataclasses import dataclass, field
from collections import deque
import time
import logging

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class DiffResult:
    """L0 frame differencing result."""
    changed: bool
    diff_area_ratio: float = 0.0
    diff_regions: list[tuple[int, int, int, int]] = field(default_factory=list)
    frame_time_ms: float = 0.0
    noise_floor: float = 0.0

    def __bool__(self) -> bool:
        return self.changed


class L0FrameDiffer:
    """
    L0: Frame-to-frame pixel differencing.

    Compares consecutive frames using pixel-level differencing with
    adaptive thresholding. Answers: "Did something on screen change?"
    """

    def __init__(
        self,
        diff_threshold: float = 0.05,
        adaptive: bool = True,
        noise_floor_samples: int = 30,
        grid_size: int = 32,
    ):
        self.diff_threshold = diff_threshold
        self.adaptive = adaptive
        self.grid_size = grid_size
        self._prev_frame: np.ndarray | None = None
        self._prev_time: float = 0.0
        self._noise_history: deque[float] = deque(maxlen=noise_floor_samples)
        self._noise_floor: float = 0.0
        self._calibrated: bool = False

    def compare(self, frame: np.ndarray) -> DiffResult:
        """Compare current frame with previous, return diff result."""
        now = time.perf_counter()
        frame_time_ms = (now - self._prev_time) * 1000 if self._prev_time > 0 else 0.0
        self._prev_time = now

        # Convert to grayscale
        if frame.ndim == 3 and frame.shape[2] == 3:
            gray = np.mean(frame.astype(np.float32), axis=2)
        else:
            gray = frame.astype(np.float32)

        if self._prev_frame is None:
            self._prev_frame = gray
            return DiffResult(
                changed=False, diff_area_ratio=0.0,
                frame_time_ms=frame_time_ms, noise_floor=self._noise_floor,
            )

        if gray.shape != self._prev_frame.shape:
            logger.warning("Frame size changed, resetting")
            self._prev_frame = gray
            return DiffResult(changed=False, diff_area_ratio=0.0, frame_time_ms=frame_time_ms)

        # Compute absolute difference
        diff = np.abs(gray - self._prev_frame)
        self._prev_frame = gray

        # Determine threshold
        if self.adaptive and self._calibrated:
            threshold = self._noise_floor * 3.0
        else:
            threshold = self.diff_threshold * 255.0

        # Binary mask of changed pixels
        changed_mask = diff > threshold
        changed_count = np.count_nonzero(changed_mask)
        total_pixels = changed_mask.size
        diff_area_ratio = changed_count / total_pixels if total_pixels > 0 else 0.0

        # Grid-based region localization
        regions = self._locate_regions(changed_mask)

        # Adaptive noise floor update
        if self.adaptive and diff_area_ratio < 0.01:
            noise_sample = float(np.mean(diff))
            self._noise_history.append(noise_sample)
            if len(self._noise_history) >= self._noise_history.maxlen:
                self._noise_floor = float(np.mean(self._noise_history))
                self._calibrated = True

        return DiffResult(
            changed=diff_area_ratio >= self.diff_threshold,
            diff_area_ratio=diff_area_ratio,
            diff_regions=regions,
            frame_time_ms=frame_time_ms,
            noise_floor=self._noise_floor,
        )

    def calibrate_noise_floor(self, stable_frames: list[np.ndarray]) -> float:
        """Calibrate noise floor from stable (no-change) frames."""
        if not stable_frames or len(stable_frames) < 2:
            return 0.0

        diffs = []
        prev = stable_frames[0].astype(np.float32)
        if prev.ndim == 3:
            prev = np.mean(prev, axis=2)

        for frame in stable_frames[1:]:
            curr = frame.astype(np.float32)
            if curr.ndim == 3:
                curr = np.mean(curr, axis=2)
            if curr.shape == prev.shape:
                diffs.append(float(np.mean(np.abs(curr - prev))))
            prev = curr

        if diffs:
            self._noise_floor = float(np.mean(diffs))
            self._noise_history.clear()
            for d in diffs:
                self._noise_history.append(d)
            self._calibrated = True
            logger.info("Noise floor calibrated: %.4f (threshold=%.4f)",
                       self._noise_floor, self._noise_floor * 3.0)

        return self._noise_floor

    def _locate_regions(self, changed_mask: np.ndarray) -> list[tuple[int, int, int, int]]:
        """Locate significant change regions using grid-based approach."""
        h, w = changed_mask.shape
        gs = self.grid_size
        regions = []

        for gy in range(0, h, gs):
            for gx in range(0, w, gs):
                cell = changed_mask[gy:gy + gs, gx:gx + gs]
                cell_density = np.count_nonzero(cell) / cell.size
                if cell_density > 0.1:
                    regions.append((gx, gy, gs, gs))

        return regions

    def reset(self) -> None:
        """Reset previous frame cache."""
        self._prev_frame = None
        self._prev_time = 0.0
        logger.debug("L0FrameDiffer reset")
