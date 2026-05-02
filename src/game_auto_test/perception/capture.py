"""
Screen capture module — multi-backend frame grabbing.

Backends (in priority order):
1. mss — fast, pure Python, cross-platform, <10ms latency (primary)
2. BitBlt (Win32 GDI) — reliable fallback, works on older systems
3. DXGI Desktop Duplication — best performance, requires dxcam package (optional)

Design constraints:
- All backends implement FrameSource Protocol
- Returns numpy ndarray (H, W, 3) BGR format
- Supports window-targeted capture (crop to client area)
- Tracks capture latency for performance monitoring
"""
from __future__ import annotations

import time
import logging
from typing import Protocol, runtime_checkable

import numpy as np

logger = logging.getLogger(__name__)


@runtime_checkable
class CaptureBackend(Protocol):
    """Capture backend protocol — all backends implement this."""
    def grab(self, region: dict | None = None) -> np.ndarray | None: ...
    @property
    def name(self) -> str: ...
    def close(self) -> None: ...


class MSSCapture:
    """mss-based screen capture — primary backend."""
    def __init__(self):
        import mss
        self._sct = mss.mss()
        self._last_latency = 0.0

    @property
    def name(self) -> str:
        return "mss"

    def grab(self, region: dict | None = None) -> np.ndarray | None:
        try:
            t0 = time.perf_counter()
            if region is None:
                monitor = self._sct.monitors[1]  # primary monitor
                region = {"top": monitor["top"], "left": monitor["left"],
                          "width": monitor["width"], "height": monitor["height"]}
            img = self._sct.grab(region)
            self._last_latency = (time.perf_counter() - t0) * 1000
            # mss returns BGRA; convert to BGR (drop alpha)
            arr = np.array(img, dtype=np.uint8)
            return arr[:, :, :3]
        except Exception as e:
            logger.error("mss grab failed: %s", e)
            return None

    @property
    def capture_latency_ms(self) -> float:
        return self._last_latency

    def close(self) -> None:
        if hasattr(self, "_sct") and self._sct:
            self._sct.close()


class BitBltCapture:
    """Win32 BitBlt-based screen capture — fallback backend."""
    def __init__(self):
        self._last_latency = 0.0
        self._hdc_screen = None
        self._hdc_mem = None
        self._hbitmap = None

    @property
    def name(self) -> str:
        return "BitBlt"

    def grab(self, region: dict | None = None) -> np.ndarray | None:
        try:
            import ctypes
            import ctypes.wintypes as w

            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32

            t0 = time.perf_counter()

            if region is None:
                x, y = 0, 0
                w_screen = user32.GetSystemMetrics(0)  # SM_CXSCREEN
                h_screen = user32.GetSystemMetrics(1)  # SM_CYSCREEN
            else:
                x, y = region.get("left", 0), region.get("top", 0)
                w_screen = region.get("width", 1920)
                h_screen = region.get("height", 1080)

            hdc_screen = user32.GetDC(0)
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
            hbitmap = gdi32.CreateCompatibleBitmap(hdc_screen, w_screen, h_screen)
            gdi32.SelectObject(hdc_mem, hbitmap)

            SRCCOPY = 0x00CC0020
            gdi32.BitBlt(hdc_mem, 0, 0, w_screen, h_screen, hdc_screen, x, y, SRCCOPY)

            # Read bitmap bits into numpy array
            bitmap_info = (w.BITMAPINFO * 1)()
            bitmap_info[0].bmiHeader.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
            bitmap_info[0].bmiHeader.biWidth = w_screen
            bitmap_info[0].bmiHeader.biHeight = -h_screen  # top-down DIB
            bitmap_info[0].bmiHeader.biPlanes = 1
            bitmap_info[0].bmiHeader.biBitCount = 32
            bitmap_info[0].bmiHeader.biCompression = 0  # BI_RGB

            buf = (ctypes.c_ubyte * (w_screen * h_screen * 4))()
            gdi32.GetDIBits(hdc_mem, hbitmap, 0, h_screen, buf, ctypes.byref(bitmap_info[0]), 0)

            gdi32.DeleteObject(hbitmap)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(0, hdc_screen)

            arr = np.frombuffer(buf, dtype=np.uint8).reshape(h_screen, w_screen, 4)
            self._last_latency = (time.perf_counter() - t0) * 1000
            return arr[:, :, :3]  # BGRA -> BGR

        except Exception as e:
            logger.error("BitBlt grab failed: %s", e)
            return None

    @property
    def capture_latency_ms(self) -> float:
        return self._last_latency

    def close(self) -> None:
        pass


class GameCapture:
    """
    High-level game screen capturer.

    Manages multiple backends and provides window-targeted capture
    (crops to the game window client area).

    Usage:
        cap = GameCapture(backend="mss")
        frame = cap.capture(hwnd)
    """

    def __init__(self, backend: str = "mss", monitor_idx: int = 1):
        self._monitor_idx = monitor_idx
        self._backend_name = backend
        self._backend: CaptureBackend
        if backend == "mss":
            self._backend = MSSCapture()
        elif backend == "bitblt":
            self._backend = BitBltCapture()
        else:
            raise ValueError(f"Unknown backend: {backend}")

    @property
    def name(self) -> str:
        return self._backend.name

    @property
    def capture_latency_ms(self) -> float:
        return self._backend.capture_latency_ms

    def capture(self, hwnd: int | None = None) -> np.ndarray | None:
        """
        Capture a frame, optionally cropped to target window.

        Args:
            hwnd: Target window HWND. If None, captures primary monitor.

        Returns:
            numpy array (H, W, 3) BGR format, or None on failure.
        """
        if hwnd is not None:
            return self._capture_window(hwnd)
        return self._backend.grab()

    def _capture_window(self, hwnd: int) -> np.ndarray | None:
        """Capture and crop to window client area."""
        import ctypes.wintypes as w
        user32 = ctypes.windll.user32

        rect = w.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            logger.warning("GetClientRect failed for hwnd=0x%X", hwnd)
            return None

        # Client rect to screen coordinates
        pt = w.POINT()
        pt.x, pt.y = 0, 0
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            logger.warning("ClientToScreen failed for hwnd=0x%X", hwnd)
            return None

        region = {
            "left": pt.x,
            "top": pt.y,
            "width": rect.right - rect.left,
            "height": rect.bottom - rect.top,
        }

        if region["width"] <= 0 or region["height"] <= 0:
            logger.warning("Invalid client rect for hwnd=0x%X: %s", hwnd, region)
            return None

        return self._backend.grab(region)

    def close(self) -> None:
        self._backend.close()
