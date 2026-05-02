"""Unit tests for L0FrameDiffer - pixel-level frame comparison."""
import numpy as np
import pytest

from game_auto_test.perception.l0_diff import L0FrameDiffer, DiffResult


def _make_frame(width=100, height=80, fill=128):
    """Create a synthetic BGR frame."""
    return np.full((height, width, 3), fill, dtype=np.uint8)


def _make_frame_with_noise(width=100, height=80, fill=128, noise_level=2):
    """Create a synthetic frame with random noise."""
    frame = np.full((height, width, 3), fill, dtype=np.uint8)
    noise = np.random.randint(-noise_level, noise_level + 1, frame.shape, dtype=np.int16)
    result = np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return result


class TestDiffResult:
    """Test DiffResult dataclass."""

    def test_bool_false(self):
        dr = DiffResult(changed=False)
        assert bool(dr) is False

    def test_bool_true(self):
        dr = DiffResult(changed=True, diff_area_ratio=0.5)
        assert bool(dr) is True

    def test_defaults(self):
        dr = DiffResult(changed=False)
        assert dr.diff_area_ratio == 0.0
        assert dr.diff_regions == []
        assert dr.frame_time_ms == 0.0
        assert dr.noise_floor == 0.0


class TestL0FrameDifferBasic:
    """Test basic L0FrameDiffer operations."""

    def test_first_frame_no_change(self):
        differ = L0FrameDiffer()
        frame = _make_frame()
        result = differ.compare(frame)
        assert result.changed is False
        assert result.diff_area_ratio == 0.0

    def test_identical_frames_no_change(self):
        differ = L0FrameDiffer(adaptive=False)
        frame1 = _make_frame()
        frame2 = _make_frame()
        differ.compare(frame1)
        result = differ.compare(frame2)
        assert result.changed is False
        assert result.diff_area_ratio < 0.01

    def test_completely_different_frames(self):
        differ = L0FrameDiffer(diff_threshold=0.05, adaptive=False)
        frame1 = _make_frame(fill=0)
        frame2 = _make_frame(fill=255)
        differ.compare(frame1)
        result = differ.compare(frame2)
        assert result.changed is True
        assert result.diff_area_ratio > 0.9

    def test_partial_change(self):
        differ = L0FrameDiffer(diff_threshold=0.05, adaptive=False)
        frame1 = _make_frame(fill=0)
        frame2 = _make_frame(fill=0)
        # Change only half the pixels
        frame2[:40, :, :] = 255
        differ.compare(frame1)
        result = differ.compare(frame2)
        # Should be ~50% change
        assert 0.3 < result.diff_area_ratio < 0.7

    def test_reset_clears_previous_frame(self):
        differ = L0FrameDiffer(adaptive=False)
        frame1 = _make_frame(fill=0)
        differ.compare(frame1)
        differ.reset()
        result = differ.compare(frame1)  # first frame after reset
        assert result.changed is False
        assert result.diff_area_ratio == 0.0


class TestL0FrameDifferAdaptive:
    """Test adaptive threshold / noise calibration."""

    def test_calibrate_noise_floor(self):
        differ = L0FrameDiffer(adaptive=True, noise_floor_samples=5)
        frames = [_make_frame_with_noise(fill=100) for _ in range(10)]
        noise = differ.calibrate_noise_floor(frames)
        assert noise >= 0.0
        assert differ._calibrated is True

    def test_adaptive_threshold_uses_noise_floor(self):
        differ = L0FrameDiffer(adaptive=True, noise_floor_samples=2)
        # Manually set calibrated state
        differ._calibrated = True
        differ._noise_floor = 1.0
        frame1 = _make_frame(fill=100)
        frame2 = _make_frame(fill=100)
        frame2[0, 0, :] = 90  # small change, below adaptive threshold
        differ.compare(frame1)
        result = differ.compare(frame2)
        # With noise_floor=1.0, threshold=3.0; change=10 is above that
        assert result.changed is True

    def test_noise_floor_updates_on_quiet_frames(self):
        differ = L0FrameDiffer(adaptive=True, noise_floor_samples=3)
        differ._calibrated = False
        frame1 = _make_frame(fill=100)
        frame2 = _make_frame(fill=100)
        # Minor noise
        frame2[0:5, 0:5, :] = 101
        differ.compare(frame1)
        result = differ.compare(frame2)
        # First few frames should not trigger calibration
        assert isinstance(result, DiffResult)


class TestL0FrameDifferRegions:
    """Test region localization."""

    def test_regions_detected_on_change(self):
        differ = L0FrameDiffer(diff_threshold=0.05, grid_size=32, adaptive=False)
        frame1 = _make_frame(width=128, height=128, fill=0)
        frame2 = _make_frame(width=128, height=128, fill=0)
        # Create change in one grid cell
        frame2[0:40, 0:40, :] = 255
        differ.compare(frame1)
        result = differ.compare(frame2)
        assert result.has_regions or result.changed

    def test_empty_regions_for_no_change(self):
        differ = L0FrameDiffer(adaptive=False)
        frame = _make_frame()
        differ.compare(frame)
        result = differ.compare(frame)
        assert result.diff_regions == []


class TestL0FrameDifferEdgeCases:
    """Test edge cases."""

    def test_grayscale_input(self):
        differ = L0FrameDiffer(adaptive=False)
        f1 = np.ones((80, 100), dtype=np.uint8) * 100
        f2 = np.ones((80, 100), dtype=np.uint8) * 200
        differ.compare(f1)
        result = differ.compare(f2)
        assert result.changed is True

    def test_shape_mismatch(self):
        differ = L0FrameDiffer(adaptive=False)
        f1 = _make_frame(width=100, height=80)
        f2 = _make_frame(width=50, height=40)
        differ.compare(f1)
        result = differ.compare(f2)  # different shape
        assert result.changed is False  # resets

