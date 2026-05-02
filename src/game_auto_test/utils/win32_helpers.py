"""
Win32 helper functions — window enumeration, coordinate conversion, focus management.

Used by recon scripts and core modules for low-level Windows interaction.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import logging

logger = logging.getLogger(__name__)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi


# --- Window Enumeration ---

def enum_windows() -> list[tuple[int, str, str]]:
    """
    Enumerate all top-level windows.

    Returns:
        List of (hwnd, window_title, class_name) tuples.
    """
    results: list[tuple[int, str, str]] = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            title_len = user32.GetWindowTextLengthW(hwnd)
            title_buf = ctypes.create_unicode_buffer(title_len + 1)
            user32.GetWindowTextW(hwnd, title_buf, title_len + 1)

            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)

            results.append((hwnd, title_buf.value, class_buf.value))
        return True

    enum_proc = WNDENUMPROC(callback)
    user32.EnumWindows(enum_proc, 0)
    return results


def find_window_by_title(title_substring: str) -> list[tuple[int, str, str]]:
    """
    Find windows whose title contains the given substring.

    Args:
        title_substring: Partial window title to match.

    Returns:
        List of matching (hwnd, title, class_name) tuples.
    """
    all_windows = enum_windows()
    return [
        (hwnd, title, cls)
        for hwnd, title, cls in all_windows
        if title_substring.lower() in title.lower()
    ]


def find_window_by_process(process_name: str) -> list[tuple[int, str, int]]:
    """
    Find windows belonging to a specific process.

    Args:
        process_name: Process name (e.g., "WutheringWaves.exe").

    Returns:
        List of (hwnd, title, pid) tuples.
    """
    all_windows = enum_windows()
    results = []

    for hwnd, title, cls in all_windows:
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            # Get process name
            handle = kernel32.OpenProcess(0x0400 | 0x0010, False, pid.value)
            if handle:
                exe_buf = ctypes.create_unicode_buffer(260)
                size = w.DWORD(260)
                if kernel32.QueryFullProcessImageNameW(handle, 0, exe_buf, ctypes.byref(size)):
                    exe_name = exe_buf.value.rsplit('\\', 1)[-1]
                    if exe_name.lower() == process_name.lower():
                        results.append((hwnd, title, pid.value))
                kernel32.CloseHandle(handle)
        except Exception:
            pass

    return results


# --- Window Information ---

def get_window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Get window rectangle (screen coordinates). Returns (left, top, right, bottom)."""
    rect = w.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return None


def get_client_rect(hwnd: int) -> tuple[int, int] | None:
    """Get client area size. Returns (width, height)."""
    rect = w.RECT()
    if user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return (rect.right - rect.left, rect.bottom - rect.top)
    return None


def client_to_screen(hwnd: int, x: int, y: int) -> tuple[int, int] | None:
    """Convert client coordinates to screen coordinates."""
    pt = w.POINT()
    pt.x, pt.y = x, y
    if user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return (pt.x, pt.y)
    return None


def screen_to_client(hwnd: int, x: int, y: int) -> tuple[int, int] | None:
    """Convert screen coordinates to client coordinates."""
    pt = w.POINT()
    pt.x, pt.y = x, y
    if user32.ScreenToClient(hwnd, ctypes.byref(pt)):
        return (pt.x, pt.y)
    return None


# --- Window State ---

def is_window(hwnd: int) -> bool:
    """Check if window handle is valid."""
    return bool(user32.IsWindow(hwnd))


def is_window_visible(hwnd: int) -> bool:
    """Check if window is visible."""
    return bool(user32.IsWindowVisible(hwnd))


def is_window_minimized(hwnd: int) -> bool:
    """Check if window is minimized."""
    return bool(user32.IsIconic(hwnd))


def get_foreground_window() -> int:
    """Get the foreground window HWND."""
    return user32.GetForegroundWindow()


def set_foreground_window(hwnd: int) -> bool:
    """Set a window to foreground. Returns True on success."""
    return bool(user32.SetForegroundWindow(hwnd))


def get_window_pid(hwnd: int) -> int:
    """Get the process ID owning this window."""
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


# --- Window State Dump ---

def dump_window_info(hwnd: int) -> dict:
    """
    Dump comprehensive window information for debugging.

    Returns a dict with all available window properties.
    """
    info = {"hwnd": hwnd, "hwnd_hex": f"0x{hwnd:X}"}

    rect = get_window_rect(hwnd)
    if rect:
        info["window_rect"] = rect
        info["window_size"] = f"{rect[2] - rect[0]}x{rect[3] - rect[1]}"

    client = get_client_rect(hwnd)
    if client:
        info["client_size"] = f"{client[0]}x{client[1]}"

    info["visible"] = is_window_visible(hwnd)
    info["minimized"] = is_window_minimized(hwnd)
    info["foreground"] = get_foreground_window() == hwnd
    info["pid"] = get_window_pid(hwnd)

    # Window title
    title_len = user32.GetWindowTextLengthW(hwnd)
    title_buf = ctypes.create_unicode_buffer(title_len + 1)
    user32.GetWindowTextW(hwnd, title_buf, title_len + 1)
    info["title"] = title_buf.value

    # Class name
    class_buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, class_buf, 256)
    info["class_name"] = class_buf.value

    # Window style
    style = user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
    info["style"] = f"0x{style:08X}"

    ex_style = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    info["ex_style"] = f"0x{ex_style:08X}"

    return info
