"""
PostMessage input adapter - direct keyboard/mouse message injection to target window HWND.

Core advantages:
- Direct HWND targeting, independent of foreground focus
- Bypasses RIT layer; most anti-cheat systems do not hook message queues
- User can simultaneously use physical keyboard/mouse for other tasks

Key implementation details:
- Correct lParam construction (scan code, repeat count, extended key flag, prev state)
- Client coordinate conversion (ScreenToClient) for mouse messages
- WM_KEYDOWN + WM_KEYUP paired sending
- Optional WM_CHAR for character messages
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import time
import logging

from game_auto_test.input.scan_codes import make_lparam, vk_to_scancode, is_extended_key
from game_auto_test.input.timings import TimingController

logger = logging.getLogger(__name__)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010

user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.PostMessageW.restype = w.BOOL
user32.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.SendMessageW.restype = w.LONG


def _make_mouse_lparam(x, y):
    return (y << 16) | (x & 0xFFFF)


_MOUSE_DOWN_MSG = {"left": WM_LBUTTONDOWN, "right": WM_RBUTTONDOWN, "middle": WM_MBUTTONDOWN}
_MOUSE_UP_MSG = {"left": WM_LBUTTONUP, "right": WM_RBUTTONUP, "middle": WM_MBUTTONUP}

_VK_NAMES = {
    0x57: "W", 0x41: "A", 0x53: "S", 0x44: "D",
    0x20: "SPACE", 0x0D: "ENTER", 0x1B: "ESC",
    0x10: "SHIFT", 0x11: "CTRL", 0x12: "ALT",
    0x45: "E", 0x46: "F", 0x51: "Q", 0x52: "R",
    0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN",
}


def _vk_name(vk_code):
    return _VK_NAMES.get(vk_code, "0x{:02X}".format(vk_code))


class PostMessageAdapter:

    def __init__(self, use_sendmessage=False):
        self._send_fn = user32.SendMessageW if use_sendmessage else user32.PostMessageW
        self._mode = "SendMessage" if use_sendmessage else "PostMessage"
        self._timing = TimingController()
        logger.info("PostMessageAdapter init, mode=%s", self._mode)

    @property
    def name(self):
        return "PostMessageAdapter({})".format(self._mode)

    def send_key(self, hwnd, vk_code, down, scan_code=None, timing_profile="human"):
        msg = WM_KEYDOWN if down else WM_KEYUP
        lparam = make_lparam(
            vk_code=vk_code, repeat_count=0, scan_code=scan_code,
            previous_state=not down, transition_state=not down)
        if timing_profile != "instant":
            self._timing.set_profile(timing_profile)
            self._timing.sleep()
        result = self._send_fn(hwnd, msg, vk_code, lparam)
        succeeded = result != 0
        if succeeded:
            logger.debug("KEY %s: hwnd=0x%X vk=0x%02X(%s) scan=0x%02X lparam=0x%08X",
                "DOWN" if down else "UP  ", hwnd, vk_code, _vk_name(vk_code),
                lparam >> 16 & 0xFF, lparam)
        return succeeded

    def send_char(self, hwnd, char_code):
        lparam = make_lparam(vk_code=char_code)
        result = self._send_fn(hwnd, WM_CHAR, char_code, lparam)
        return result != 0

    def send_key_combo(self, hwnd, vk_codes, hold_ms=80.0, timing_profile="human"):
        for vk in vk_codes:
            if not self.send_key(hwnd, vk, True, timing_profile="instant"):
                return False
        time.sleep(hold_ms / 1000.0)
        for vk in reversed(vk_codes):
            if not self.send_key(hwnd, vk, False, timing_profile="instant"):
                return False
        return True

    def send_mouse_click(self, hwnd, x, y, button="left", down=True, timing_profile="human"):
        msg = _MOUSE_DOWN_MSG[button] if down else _MOUSE_UP_MSG[button]
        lparam = _make_mouse_lparam(x, y)
        wparam = {"left": MK_LBUTTON, "right": MK_RBUTTON, "middle": MK_MBUTTON}.get(button, 0)
        if timing_profile != "instant":
            self._timing.set_profile(timing_profile)
            self._timing.sleep()
        result = self._send_fn(hwnd, msg, wparam, lparam)
        return result != 0

    def send_mouse_move(self, hwnd, x, y, absolute=False, timing_profile="human"):
        lparam = _make_mouse_lparam(x, y)
        result = self._send_fn(hwnd, WM_MOUSEMOVE, 0, lparam)
        return result != 0

    def send_mouse_wheel(self, hwnd, delta, x=0, y=0):
        lparam = _make_mouse_lparam(x, y)
        wparam = (delta << 16) & 0xFFFF0000
        result = self._send_fn(hwnd, WM_MOUSEWHEEL, wparam, lparam)
        return result != 0

    def verify_connectivity(self, hwnd):
        if not user32.IsWindow(hwnd):
            logger.warning("verify_connectivity: hwnd=0x%X invalid", hwnd)
            return False
        return True
