"""
SendInput 输入适配器 — PostMessage 的降级方案

使用场景:
- PostMessage 被反作弊拦截 (消息投递成功但游戏不响应)
- 游戏使用 Raw Input API 读取键鼠 (不处理 Windows 消息)
- 需要硬件级模拟 (SendInput 在驱动层看起来更像真实设备)

代价:
- 需要窗口前台焦点 (会打扰用户)
- 延迟更高 (硬件事件队列)

S0 阶段: 最小实现用于与 PostMessage 对比测试
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import logging
import time

from game_auto_test.input.scan_codes import vk_to_scancode, is_extended_key
from game_auto_test.input.timings import TimingController

logger = logging.getLogger(__name__)

user32 = ctypes.windll.user32

# ─── SendInput 结构体 ────────────────────────────────────────────

INPUT_KEYBOARD = 1
INPUT_MOUSE = 2

KEYEVENTF_KEYDOWN = 0x0000  # WM_KEYDOWN 等价 (lParam transition=0)
KEYEVENTF_KEYUP = 0x0002    # WM_KEYUP 等价
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_SCANCODE = 0x0008  # 使用扫描码而非虚拟键码


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", w.WORD),
        ("wScan", w.WORD),
        ("dwFlags", w.DWORD),
        ("time", w.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", w.LONG),
        ("dy", w.LONG),
        ("mouseData", w.DWORD),
        ("dwFlags", w.DWORD),
        ("time", w.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", w.DWORD),
        ("union", INPUT_UNION),
    ]


# UINT SendInput(UINT cInputs, LPINPUT pInputs, int cbSize);
user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = w.UINT


class SendInputAdapter:
    """
    SendInput 输入后端 — PostMessage 的降级方案。

    使用 Windows SendInput API 注入键盘/鼠标事件。
    需要目标窗口保持前台焦点。

    S0 阶段: 最小实现用于与 PostMessage 对比测试。
    """

    def __init__(self):
        self._timing = TimingController()
        logger.info("SendInputAdapter 初始化")

    @property
    def name(self) -> str:
        return "SendInputAdapter"

    def send_key(
        self,
        hwnd: int,
        vk_code: int,
        down: bool,
        scan_code: int | None = None,
        timing_profile: str = "human",
    ) -> bool:
        """
        通过 SendInput 发送键盘事件。

        注意: hwnd 参数在此适配器中不直接使用。
        SendInput 向系统输入队列注入，事件投递到前台窗口。
        调用方需确保目标窗口在发送前已获得前台焦点。
        """
        if scan_code is None:
            scan_code = vk_to_scancode(vk_code)

        flags = KEYEVENTF_SCANCODE
        if not down:
            flags |= KEYEVENTF_KEYUP
        if is_extended_key(vk_code):
            flags |= KEYEVENTF_EXTENDEDKEY

        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.union.ki.wVk = 0  # 使用扫描码模式
        inp.union.ki.wScan = scan_code
        inp.union.ki.dwFlags = flags
        inp.union.ki.time = 0
        inp.union.ki.dwExtraInfo = ctypes.pointer(ctypes.c_ulong(0))

        if timing_profile != "instant":
            self._timing.set_profile(timing_profile)
            self._timing.sleep()

        sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        return sent == 1

    def send_mouse_click(
        self,
        hwnd: int,
        x: int,
        y: int,
        button: str = "left",
        down: bool = True,
        timing_profile: str = "human",
    ) -> bool:
        """SendInput 鼠标点击 (S0 阶段最小实现)"""
        # S0 阶段: 占位, SendInput 鼠标实现较复杂
        # 目前使用 PostMessage 进行鼠标测试
        logger.warning("SendInputAdapter.send_mouse_click: 未实现 (S0 阶段)")
        return False

    def send_mouse_move(
        self,
        hwnd: int,
        x: int,
        y: int,
        absolute: bool = False,
        timing_profile: str = "human",
    ) -> bool:
        """SendInput 鼠标移动 (S0 阶段最小实现)"""
        logger.warning("SendInputAdapter.send_mouse_move: 未实现 (S0 阶段)")
        return False

    def verify_connectivity(self, hwnd: int) -> bool:
        return user32.IsWindow(hwnd)
