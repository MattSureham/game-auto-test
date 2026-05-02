"""
Windows 键盘扫描码映射表

用途:
- PostMessage 的 lParam 需要正确的硬件扫描码
- MapVirtualKey 可能被 hook，本地映射表作为备选
- 支持扩展键 (右Alt, 右Ctrl, 小键盘等) 的正确标识

参考: https://learn.microsoft.com/en-us/windows/win32/inputdev/about-keyboard-input#scan-codes
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w

# ─── ctypes Win32 绑定 ───────────────────────────────────────────

user32 = ctypes.windll.user32

# MapVirtualKey 映射类型
MAPVK_VK_TO_VSC = 0  # 虚拟键码 → 扫描码
MAPVK_VSC_TO_VK = 1  # 扫描码 → 虚拟键码
MAPVK_VK_TO_CHAR = 2  # 虚拟键码 → 字符


def vk_to_scancode(vk_code: int) -> int:
    """
    虚拟键码 → 硬件扫描码。

    优先使用 MapVirtualKey API，失败时回退到静态映射表。

    Args:
        vk_code: 虚拟键码 (如 0x57 = 'W')

    Returns:
        硬件扫描码 (如 0x11 = 'W' 键)
    """
    result = user32.MapVirtualKeyW(vk_code, MAPVK_VK_TO_VSC)
    if result != 0:
        return result
    # 回退到静态表
    return _VK_TO_SCAN.get(vk_code, 0)


def is_extended_key(vk_code: int) -> bool:
    """
    判断是否为扩展键。

    扩展键需要在 lParam 中设置第 24 位 (0x01000000)。

    扩展键包括:
    - 右 Alt (VK_RMENU), 右 Ctrl (VK_RCONTROL)
    - Insert, Delete, Home, End, Page Up, Page Down
    - 方向键 (Arrow keys)
    - 小键盘 / 键
    - 左 Windows 键
    """
    return vk_code in _EXTENDED_KEYS


def make_lparam(
    vk_code: int,
    repeat_count: int = 0,
    scan_code: int | None = None,
    extended: bool | None = None,
    previous_state: bool = False,
    transition_state: bool = False,
    context_code: bool = False,
) -> int:
    """
    构造 WM_KEYDOWN / WM_KEYUP 的 lParam。

    lParam 位布局 (32-bit):
    ┌──────────┬──────┬─────┬─────────┬───────────────┐
    │ 31-30    │ 29   │ 28  │ 27-25   │ 24            │
    │ reserved │ ctxt │ prev│ (0)     │ extended      │
    ├──────────┼──────┼─────┼─────────┼───────────────┤
    │ 23-16    │ 15-0 │
    │ scan_code│ repeat_count │
    └──────────┴──────┴─────┴─────────┴───────────────┘

    Args:
        vk_code: 虚拟键码
        repeat_count: 重复计数 (WM_KEYDOWN 从 0 开始)
        scan_code: 硬件扫描码 (None 时自动获取)
        extended: 是否扩展键 (None 时自动判断)
        previous_state: 前一个键状态 (0=之前是释放, 1=之前是按下)
        transition_state: 转换状态 (0=按下, 1=释放)
        context_code: Alt 键上下文 (1=Alt 被按下)

    Returns:
        完整的 32-bit lParam 值
    """
    if scan_code is None:
        scan_code = vk_to_scancode(vk_code)
    if extended is None:
        extended = is_extended_key(vk_code)

    lparam = (
        (scan_code << 16)
        | (repeat_count & 0xFFFF)
        | (0x01000000 if extended else 0)
        | (0x20000000 if context_code else 0)
        | (0x40000000 if previous_state else 0)
        | (0x80000000 if transition_state else 0)
    )
    return lparam


# ─── 静态映射表 (MapVirtualKey 回退) ────────────────────────────

_VK_TO_SCAN: dict[int, int] = {
    # 字母键
    0x41: 0x1E,  # A
    0x42: 0x30,  # B
    0x43: 0x2E,  # C
    0x44: 0x20,  # D
    0x45: 0x12,  # E
    0x46: 0x21,  # F
    0x47: 0x22,  # G
    0x48: 0x23,  # H
    0x49: 0x17,  # I
    0x4A: 0x24,  # J
    0x4B: 0x25,  # K
    0x4C: 0x26,  # L
    0x4D: 0x32,  # M
    0x4E: 0x31,  # N
    0x4F: 0x18,  # O
    0x50: 0x19,  # P
    0x51: 0x10,  # Q
    0x52: 0x13,  # R
    0x53: 0x1F,  # S
    0x54: 0x14,  # T
    0x55: 0x16,  # U
    0x56: 0x2F,  # V
    0x57: 0x11,  # W
    0x58: 0x2D,  # X
    0x59: 0x15,  # Y
    0x5A: 0x2C,  # Z
    # 数字键
    0x30: 0x0B,  # 0
    0x31: 0x02,  # 1
    0x32: 0x03,  # 2
    0x33: 0x04,  # 3
    0x34: 0x05,  # 4
    0x35: 0x06,  # 5
    0x36: 0x07,  # 6
    0x37: 0x08,  # 7
    0x38: 0x09,  # 8
    0x39: 0x0A,  # 9
    # 功能键
    0x70: 0x3B,  # F1
    0x71: 0x3C,  # F2
    0x72: 0x3D,  # F3
    0x73: 0x3E,  # F4
    0x74: 0x3F,  # F5
    0x75: 0x40,  # F6
    0x76: 0x41,  # F7
    0x77: 0x42,  # F8
    0x78: 0x43,  # F9
    0x79: 0x44,  # F10
    0x7A: 0x57,  # F11
    0x7B: 0x58,  # F12
    # 导航键
    0x1B: 0x01,  # ESC
    0x09: 0x0F,  # TAB
    0x14: 0x3A,  # CAPS LOCK
    0x10: 0x2A,  # SHIFT (左)
    0xA0: 0x2A,  # LSHIFT
    0xA1: 0x36,  # RSHIFT
    0x11: 0x1D,  # CTRL (左)
    0xA2: 0x1D,  # LCTRL
    0xA3: 0x1D,  # RCTRL (扩展键!)
    0x12: 0x38,  # ALT (左)
    0xA4: 0x38,  # LALT
    0xA5: 0x38,  # RALT (扩展键!)
    0x20: 0x39,  # SPACE
    0x0D: 0x1C,  # ENTER
    0x08: 0x0E,  # BACKSPACE
    # 小键盘
    0x60: 0x52,  # NUMPAD0
    0x61: 0x4F,  # NUMPAD1
    0x62: 0x50,  # NUMPAD2
    0x63: 0x51,  # NUMPAD3
    0x64: 0x4B,  # NUMPAD4
    0x65: 0x4C,  # NUMPAD5
    0x66: 0x4D,  # NUMPAD6
    0x67: 0x47,  # NUMPAD7
    0x68: 0x48,  # NUMPAD8
    0x69: 0x49,  # NUMPAD9
    0x6A: 0x37,  # NUMPAD *
    0x6B: 0x4E,  # NUMPAD +
    0x6D: 0x4A,  # NUMPAD -
    0x6E: 0x53,  # NUMPAD .
    0x6F: 0x35,  # NUMPAD / (扩展键!)
    # 方向键 (全部扩展键)
    0x25: 0x4B,  # LEFT
    0x26: 0x48,  # UP
    0x27: 0x4D,  # RIGHT
    0x28: 0x50,  # DOWN
}

# 扩展键集合
_EXTENDED_KEYS: set[int] = {
    0xA3,  # RCTRL
    0xA5,  # RALT
    0x25,  # LEFT
    0x26,  # UP
    0x27,  # RIGHT
    0x28,  # DOWN
    0x2D,  # INSERT
    0x2E,  # DELETE
    0x24,  # HOME
    0x23,  # END
    0x21,  # PAGE UP
    0x22,  # PAGE DOWN
    0x5B,  # LWIN
    0x5C,  # RWIN
    0x5D,  # APPS
    0x6F,  # NUMPAD /
    0x6A,  # NUMPAD * (不扩展但特殊)
}
