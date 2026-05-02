"""Unit tests for screen capture backends (mss, BitBlt, GameCapture)."""
import pytest
import numpy as np

from game_auto_test.perception.capture import GameCapture, MSSCapture, BitBltCapture


class TestGameCaptureInit:
    """Test GameCapture construction and backend selection."""

    def test_default_backend_mss(self):
        cap = GameCapture()
        assert cap.name == "mss"

    def test_explicit_backend_mss(self):
        cap = GameCapture(backend="mss")
        assert cap.name == "mss"

    def test_unknown_backend_raises(self):
        with pytest.raises(ValueError):
            GameCapture(backend="nonexistent")

    def test_capture_without_hwnd(self):
        cap = GameCapture(backend="mss")
        frame = cap.capture(hwnd=None)
        # Should return array or None (depends on whether display is available)
        if frame is not None:
            assert isinstance(frame, np.ndarray)
            assert frame.ndim == 3
            assert frame.shape[2] == 3  # BGR
        cap.close()

    def test_close(self):
        cap = GameCapture(backend="mss")
        cap.close()  # should not raise


class TestMSSCapture:
    """Test mss backend specifically."""

    def test_name(self):
        cap = MSSCapture()
        assert cap.name == "mss"

    def test_grab_fullscreen(self):
        cap = MSSCapture()
        frame = cap.grab(region=None)
        if frame is not None:
            assert isinstance(frame, np.ndarray)
            assert frame.ndim == 3
            assert frame.shape[2] == 3
            # Should be reasonably large
            assert frame.shape[0] > 100
            assert frame.shape[1] > 100
        cap.close()

    def test_grab_region(self):
        cap = MSSCapture()
        region = {"top": 0, "left": 0, "width": 100, "height": 100}
        frame = cap.grab(region=region)
        if frame is not None:
            assert frame.shape[0] == 100
            assert frame.shape[1] == 100
        cap.close()

    def test_latency_tracked(self):
        cap = MSSCapture()
        cap.grab()
        latency = cap.capture_latency_ms
        assert latency >= 0
        cap.close()


class TestCaptureLatency:
    """Test capture latency tracking."""

    def test_game_capture_latency(self):
        cap = GameCapture(backend="mss")
        cap.capture()
        latency = cap.capture_latency_ms
        assert latency >= 0
        cap.close()


class TestCaptureMultipleCalls:
    """Test that multiple captures work without corruption."""

    def test_multiple_captures(self):
        cap = GameCapture(backend="mss")
        frames = []
        for i in range(5):
            frame = cap.capture()
            if frame is not None:
                frames.append(frame)
            else:
                break
        assert len(frames) > 0
        # All frames should have same shape
        for f in frames[1:]:
            assert f.shape == frames[0].shape
        cap.close()

