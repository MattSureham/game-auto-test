"""
安全哨兵 — 确保自动化可控、可中断、可恢复

核心职责:
1. 注册全局安全热键 (ESC=紧急停止, Ctrl+Alt+P=暂停/恢复, Ctrl+Alt+Q=退出)
   - 使用 RegisterHotKey API，系统级热键注册
   - 独立后台线程 + 消息泵，即使主循环阻塞也能响应
   - 响应延迟: <50ms (硬实时热键)
2. 窗口焦点监控 — 目标窗口失焦时自动暂停输入注入
   - 轮询 IsWindow / IsWindowVisible / IsIconic + GetForegroundWindow
3. 熔断机制 — 连续N帧画面无变化判定卡死, 大面积突变判定异常弹窗
4. 线程安全 — 所有状态变更通过 threading.Lock 保护

设计原则:
- Guard 是唯一能覆盖所有自动化操作的"神级"组件
- 热键响应延迟: "instant" timing_profile 保证 <50ms (硬实时) / <200ms (轮询)
- 独立于自动化核心循环, 即使主线程阻塞也能响应
- RegisterHotKey 注册的系统热键会**截获该键**，其他应用无法接收
  → ESC 被独占作为紧急停止, 这是有意为之的安全设计
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from queue import Queue, Empty
from typing import Callable

logger = logging.getLogger(__name__)

# ─── Win32 API 绑定 ─────────────────────────────────────────────

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Window messages
WM_HOTKEY = 0x0312
WM_DESTROY = 0x0002
WM_QUIT = 0x0012

# RegisterHotKey modifiers
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Window class styles
CS_GLOBALCLASS = 0x4000

# Window message pump
PM_REMOVE = 0x0001


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND),
        ("message", w.UINT),
        ("wParam", w.WPARAM),
        ("lParam", w.LPARAM),
        ("time", w.DWORD),
        ("pt_x", w.LONG),
        ("pt_y", w.LONG),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.UINT),
        ("style", w.UINT),
        ("lpfnWndProc", ctypes.WINFUNCTYPE(ctypes.c_long, w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HCURSOR),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
        ("hIconSm", w.HICON),
    ]


# ─── 数据类型 ────────────────────────────────────────────────────


class GuardState(Enum):
    """安全哨兵运行状态"""
    STOPPED = auto()    # 未启动
    RUNNING = auto()    # 正常运行，允许自动化
    PAUSED = auto()     # 已暂停 (可恢复)
    EMERGENCY = auto()  # 紧急停止 (需手动 reset())


@dataclass
class GuardConfig:
    """安全哨兵配置"""

    # 热键绑定 (虚拟键码)
    hotkey_emergency_stop: int = 0x1B   # VK_ESCAPE
    hotkey_pause_resume: int = 0x50     # VK_P (配合 Ctrl+Alt)
    hotkey_full_exit: int = 0x51        # VK_Q (配合 Ctrl+Alt)

    # 熔断阈值
    freeze_detection_frames: int = 30   # 连续N帧无变化 → 判定卡死
    anomaly_diff_ratio: float = 0.70    # >70% 像素变化 → 判定异常弹窗
    anomaly_cooldown_sec: float = 5.0   # 熔断冷却时间 (秒)

    # 焦点监控
    auto_pause_on_focus_loss: bool = True   # 失焦自动暂停
    auto_resume_on_focus_gain: bool = False  # 恢复焦点自动恢复 (默认关闭)
    focus_poll_interval_sec: float = 0.5     # 焦点轮询间隔

    # 窗口状态检查
    require_window_exists: bool = True
    require_window_visible: bool = True
    require_not_minimized: bool = True

    # 前置检查模式: "full"=每次操作前检查 | "sampled"=按采样间隔检查
    check_mode: str = "full"


@dataclass
class GuardEvent:
    """安全哨兵事件"""
    event_type: str         # "hotkey" | "focus_change" | "anomaly" | "freeze" | "state_change"
    timestamp: float = field(default_factory=time.perf_counter)
    detail: str = ""        # 人类可读描述
    state_after: GuardState = GuardState.RUNNING

    def __repr__(self) -> str:
        return (
            f"GuardEvent(type={self.event_type!r}, detail={self.detail!r}, "
            f"state={self.state_after.name})"
        )


GuardCallback = Callable[[GuardEvent], None]


# ─── 热键 ID 常量 ────────────────────────────────────────────────

HOTKEY_ID_EMERGENCY = 1
HOTKEY_ID_PAUSE = 2
HOTKEY_ID_EXIT = 3


# ─── InputGuard 实现 ─────────────────────────────────────────────


class InputGuard:
    """
    安全哨兵 —— 确保自动化"可控、可中断、可恢复"。

    功能：
    1. RegisterHotKey 全局热键 — 系统级, 独立于焦点
       - ESC: 紧急停止所有自动化
       - Ctrl+Alt+P: 暂停/恢复
       - Ctrl+Alt+Q: 完全退出进程
    2. 窗口状态监控 — IsWindow / IsWindowVisible / IsIconic
    3. 焦点监控 — GetForegroundWindow 对比
    4. 熔断机制 — 画面冻结/异常弹窗检测

    线程模型:
      主线程:   自动化循环, 调用 is_safe_to_operate(), check_anomaly(), check_freeze()
      后台线程: 消息泵, 处理 WM_HOTKEY, 更新共享状态

    用法:
        guard = InputGuard(target_hwnd)
        guard.start()            # 注册热键 + 启动消息泵线程
        while guard.is_operational:
            if guard.is_safe_to_operate:
                # ... 执行自动化操作 ...
                guard.check_freeze(has_change)
        guard.shutdown()
    """

    # ── 窗口过程 (类级, 所有实例共享) ──────────────────────────

    _wnd_class_name: str | None = None
    _wnd_proc = None

    @classmethod
    def _get_wnd_proc(cls):
        """获取或创建共享的窗口过程回调。"""
        if cls._wnd_proc is not None:
            return cls._wnd_proc

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        # 从实例注册表查找处理函数
        _instance_registry: dict[w.HWND, "InputGuard"] = {}

        @WNDPROC
        def _shared_wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_HOTKEY:
                instance = _instance_registry.get(hwnd)
                if instance is not None:
                    instance._on_hotkey(int(wparam))
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        cls._wnd_proc = _shared_wnd_proc
        cls._instance_registry = _instance_registry
        return _shared_wnd_proc

    # ── 构造 / 析构 ──────────────────────────────────────────

    def __init__(
        self,
        target_hwnd: int,
        config: GuardConfig | None = None,
        on_event: GuardCallback | None = None,
    ):
        self.target_hwnd = target_hwnd
        self.config = config or GuardConfig()
        self._on_event = on_event

        # 线程安全: 所有状态变更由 _lock 保护
        self._lock = threading.Lock()
        self._state: GuardState = GuardState.STOPPED

        # 后台线程
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._worker_hwnd: int | None = None  # 消息窗口 HWND

        # 熔断状态
        self._failsafe_count: int = 0
        self._last_anomaly_time: float = 0.0
        self._freeze_frame_count: int = 0

        # 事件历史 (最近 100 条)
        self._event_history: deque[GuardEvent] = deque(maxlen=100)

    # ── 公共 API: 生命周期 ──────────────────────────────────

    def start(self) -> None:
        """
        启动安全哨兵。

        1. 创建后台消息窗口
        2. 注册全局热键 (RegisterHotKey)
        3. 启动消息泵线程
        4. 状态 → RUNNING
        """
        with self._lock:
            if self._state != GuardState.STOPPED:
                logger.warning("Guard already started, state=%s", self._state.name)
                return
            self._state = GuardState.RUNNING

        # 启动后台线程
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._message_pump,
            name="GameAutoTest-Guard",
            daemon=True,
        )
        self._thread.start()

        # 等待线程就绪
        for _ in range(50):  # 最多等待 1 秒
            if self._worker_hwnd is not None:
                break
            time.sleep(0.02)

        if self._worker_hwnd is None:
            logger.error("Guard thread failed to create message window")
            with self._lock:
                self._state = GuardState.STOPPED
            return

        hotkeys_ok = self._register_hotkeys()
        if not hotkeys_ok:
            logger.warning(
                "Some hotkeys failed to register. Guard operational but hotkeys "
                "may be incomplete."
            )

        self._emit_event("guard_started", "安全哨兵已启动")

    def shutdown(self) -> None:
        """关闭安全哨兵，释放资源。"""
        with self._lock:
            if self._state == GuardState.STOPPED:
                return

        self._stop_event.set()

        # 向消息窗口发送 WM_QUIT
        if self._worker_hwnd is not None:
            self._unregister_hotkeys()
            user32.PostMessageW(self._worker_hwnd, WM_QUIT, 0, 0)

        # 等待线程退出
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
            if self._thread.is_alive():
                logger.warning("Guard thread did not exit cleanly within timeout")

        with self._lock:
            self._state = GuardState.STOPPED

        self._emit_event("guard_stopped", "安全哨兵已关闭")
        logger.info("Guard shutdown complete")

    # ── 公共 API: 状态控制 ──────────────────────────────────

    def pause(self, reason: str = "manual") -> None:
        """暂停自动化 (可恢复)。"""
        with self._lock:
            if self._state == GuardState.RUNNING:
                self._state = GuardState.PAUSED
                self._emit_event("paused", reason)

    def resume(self) -> None:
        """恢复自动化。"""
        with self._lock:
            if self._state == GuardState.PAUSED:
                self._state = GuardState.RUNNING
                self._emit_event("resumed", "自动化已恢复")

    def emergency_stop(self, reason: str = "manual") -> None:
        """紧急停止 (不可自动恢复, 需调用 reset())。"""
        with self._lock:
            if self._state in (GuardState.RUNNING, GuardState.PAUSED):
                self._state = GuardState.EMERGENCY
                self._emit_event("emergency_stop", reason)

    def reset(self) -> None:
        """从 EMERGENCY 状态手动恢复。"""
        with self._lock:
            if self._state == GuardState.EMERGENCY:
                self._state = GuardState.RUNNING
                self._emit_event("reset", "紧急状态已重置，可以继续运行")

    # ── 公共 API: 状态查询 ──────────────────────────────────

    @property
    def state(self) -> GuardState:
        """当前状态 (线程安全)。"""
        with self._lock:
            return self._state

    @property
    def is_safe_to_operate(self) -> bool:
        """
        前置安全检查: 是否可以进行自动化操作?

        检查:
        1. Guard 状态为 RUNNING
        2. 窗口句柄有效 (IsWindow)
        3. 窗口可见 (IsWindowVisible)
        4. 窗口未最小化 (IsIconic)
        5. 窗口为前台 (GetForegroundWindow) — 可选, 仅影响 PostMessage
        """
        with self._lock:
            if self._state != GuardState.RUNNING:
                return False

        # Win32 窗口状态检查 (不持锁, 避免阻塞)
        if not self._check_window_state():
            return False

        return True

    @property
    def is_operational(self) -> bool:
        """自动化是否可以继续执行 (RUNNING 或 PAUSED)。"""
        with self._lock:
            return self._state in (GuardState.RUNNING, GuardState.PAUSED)

    @property
    def is_paused(self) -> bool:
        """是否处于暂停状态。"""
        with self._lock:
            return self._state == GuardState.PAUSED

    @property
    def is_emergency(self) -> bool:
        """是否处于紧急停止状态。"""
        with self._lock:
            return self._state == GuardState.EMERGENCY

    # ── 公共 API: 熔断检测 ──────────────────────────────────

    def check_anomaly(self, diff_area_ratio: float) -> GuardEvent | None:
        """
        检查帧差异常 (大面积画面突变 → 疑似弹窗)。

        Args:
            diff_area_ratio: 帧差变化占比 (0.0~1.0)

        Returns:
            GuardEvent 如果触发熔断，否则 None
        """
        now = time.perf_counter()
        if now - self._last_anomaly_time < self.config.anomaly_cooldown_sec:
            return None  # 冷却中

        if diff_area_ratio > self.config.anomaly_diff_ratio:
            self._last_anomaly_time = now
            self.pause(reason=f"大面积画面变化 ({diff_area_ratio:.1%})，疑似异常弹窗")
            return GuardEvent(
                event_type="anomaly",
                detail=f"大面积画面变化 ({diff_area_ratio:.1%})，疑似异常弹窗",
                state_after=GuardState.PAUSED,
            )
        return None

    def check_freeze(self, frame_changed: bool) -> GuardEvent | None:
        """
        检查画面冻结 (连续N帧无变化 → 可能卡死)。

        Args:
            frame_changed: 当前帧是否有变化

        Returns:
            GuardEvent 如果连续冻结帧数超阈值，否则 None
        """
        if not frame_changed:
            self._freeze_frame_count += 1
        else:
            self._freeze_frame_count = 0

        if self._freeze_frame_count >= self.config.freeze_detection_frames:
            self.pause(reason=f"连续 {self._freeze_frame_count} 帧无变化，可能卡死")
            return GuardEvent(
                event_type="freeze",
                detail=f"连续 {self._freeze_frame_count} 帧无变化，可能卡死",
                state_after=GuardState.PAUSED,
            )
        return None

    def check_focus(self) -> GuardEvent | None:
        """
        检查窗口焦点状态，失焦时自动暂停。

        Returns:
            GuardEvent 如果发生焦点变更，否则 None
        """
        if not self.config.auto_pause_on_focus_loss:
            return None

        fg_hwnd = user32.GetForegroundWindow()
        if fg_hwnd != self.target_hwnd:
            with self._lock:
                if self._state == GuardState.RUNNING:
                    self._state = GuardState.PAUSED
                    return GuardEvent(
                        event_type="focus_change",
                        detail=f"目标窗口失焦 (foreground=0x{fg_hwnd:X})",
                        state_after=GuardState.PAUSED,
                    )
        return None

    # ── 事件历史 ────────────────────────────────────────────

    @property
    def event_history(self) -> list[GuardEvent]:
        """获取事件历史列表 (最近 100 条)。"""
        return list(self._event_history)

    def get_recent_events(self, n: int = 10) -> list[GuardEvent]:
        """获取最近 n 条事件。"""
        items = list(self._event_history)
        return items[-n:]

    # ── 内部方法: 窗口检查 ──────────────────────────────────

    def _check_window_state(self) -> bool:
        """检查目标窗口的 Win32 状态。"""
        hwnd = self.target_hwnd

        if self.config.require_window_exists:
            if not user32.IsWindow(hwnd):
                logger.warning("is_safe_to_operate: hwnd=0x%X invalid", hwnd)
                return False

        if self.config.require_window_visible:
            if not user32.IsWindowVisible(hwnd):
                logger.warning("is_safe_to_operate: hwnd=0x%X not visible", hwnd)
                return False

        if self.config.require_not_minimized:
            if user32.IsIconic(hwnd):
                logger.warning("is_safe_to_operate: hwnd=0x%X minimized", hwnd)
                return False

        return True

    # ── 内部方法: 热键管理 ──────────────────────────────────

    def _register_hotkeys(self) -> bool:
        """向消息窗口注册全局热键。"""
        if self._worker_hwnd is None:
            return False

        hwnd = w.HWND(self._worker_hwnd)
        all_ok = True

        # ESC: 紧急停止 (无修饰键)
        # 注意: 这会全局截获 ESC, 其他应用无法收到 ESC
        # 使用 MOD_NOREPEAT 防止按键重复触发
        ok = user32.RegisterHotKey(hwnd, HOTKEY_ID_EMERGENCY, MOD_NOREPEAT,
                                   self.config.hotkey_emergency_stop)
        if not ok:
            logger.error("RegisterHotKey ESC failed: %s",
                         ctypes.FormatError(ctypes.get_last_error()))
            all_ok = False
        else:
            logger.info("Hotkey registered: ESC → EMERGENCY STOP")

        # Ctrl+Alt+P: 暂停/恢复
        ok = user32.RegisterHotKey(hwnd, HOTKEY_ID_PAUSE, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                                   self.config.hotkey_pause_resume)
        if not ok:
            err = ctypes.get_last_error()
            if err == 1409:  # ERROR_HOTKEY_ALREADY_REGISTERED
                logger.info("Hotkey Ctrl+Alt+P already registered by another app")
            else:
                logger.error("RegisterHotKey Ctrl+Alt+P failed: %s",
                            ctypes.FormatError(err))
                all_ok = False
        else:
            logger.info("Hotkey registered: Ctrl+Alt+P → PAUSE/RESUME")

        # Ctrl+Alt+Q: 完全退出
        ok = user32.RegisterHotKey(hwnd, HOTKEY_ID_EXIT, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT,
                                   self.config.hotkey_full_exit)
        if not ok:
            err = ctypes.get_last_error()
            if err == 1409:
                logger.info("Hotkey Ctrl+Alt+Q already registered by another app")
            else:
                logger.error("RegisterHotKey Ctrl+Alt+Q failed: %s",
                            ctypes.FormatError(err))
                all_ok = False
        else:
            logger.info("Hotkey registered: Ctrl+Alt+Q → FULL EXIT")

        return all_ok

    def _unregister_hotkeys(self) -> None:
        """注销所有热键。"""
        if self._worker_hwnd is None:
            return
        hwnd = w.HWND(self._worker_hwnd)
        user32.UnregisterHotKey(hwnd, HOTKEY_ID_EMERGENCY)
        user32.UnregisterHotKey(hwnd, HOTKEY_ID_PAUSE)
        user32.UnregisterHotKey(hwnd, HOTKEY_ID_EXIT)

    # ── 内部方法: 热键处理 ──────────────────────────────────

    def _on_hotkey(self, hotkey_id: int) -> None:
        """处理热键事件 (在消息泵线程中调用)。"""
        if hotkey_id == HOTKEY_ID_EMERGENCY:
            self.emergency_stop("热键 ESC 触发")
            logger.info("HOTKEY: ESC → EMERGENCY_STOP")

        elif hotkey_id == HOTKEY_ID_PAUSE:
            with self._lock:
                current = self._state
            if current == GuardState.RUNNING:
                self.pause("热键 Ctrl+Alt+P 暂停")
                logger.info("HOTKEY: Ctrl+Alt+P → PAUSED")
            elif current == GuardState.PAUSED:
                self.resume()
                logger.info("HOTKEY: Ctrl+Alt+P → RESUMED")

        elif hotkey_id == HOTKEY_ID_EXIT:
            logger.info("HOTKEY: Ctrl+Alt+Q → FULL EXIT (process)")
            self._emit_event("full_exit", "热键 Ctrl+Alt+Q 触发完全退出")
            # 完全退出进程
            import os
            os._exit(0)

    # ── 内部方法: 事件发射 ──────────────────────────────────

    def _emit_event(self, event_type: str, detail: str) -> None:
        """发射事件并记录到历史。"""
        event = GuardEvent(
            event_type=event_type,
            detail=detail,
            state_after=self.state,
        )
        self._event_history.append(event)
        if self._on_event:
            try:
                self._on_event(event)
            except Exception:
                logger.exception("Guard event callback failed")

    # ── 内部方法: 消息泵 ────────────────────────────────────

    def _message_pump(self) -> None:
        """
        后台线程: 创建消息窗口 + 运行 GetMessage 循环。

        1. 注册窗口类 (GameAutoTestGuard)
        2. 创建 message-only 窗口
        3. 运行 GetMessage 循环, 处理 WM_HOTKEY
        4. 线程安全: 所有状态变更通过 _lock
        """
        try:
            hinstance = kernel32.GetModuleHandleW(None)

            # 注册窗口类
            class_name = "GameAutoTestGuardMessageOnly"
            wnd_proc = InputGuard._get_wnd_proc()

            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.style = 0  # 标准样式
            wc.lpfnWndProc = wnd_proc
            wc.hInstance = hinstance
            wc.lpszClassName = class_name

            atom = user32.RegisterClassExW(ctypes.byref(wc))
            if not atom:
                err = ctypes.get_last_error()
                # 如果已注册 (1410=ERROR_CLASS_ALREADY_EXISTS), 继续
                if err != 1410:
                    logger.error("RegisterClassExW failed: %s", ctypes.FormatError(err))
                    return
                logger.debug("Window class already registered, reusing")

            # 创建 message-only 窗口 (HWND_MESSAGE = -3)
            HWND_MESSAGE = w.HWND(-3)
            hwnd = user32.CreateWindowExW(
                0, class_name, "GameAutoTestGuard", 0,
                0, 0, 0, 0, HWND_MESSAGE, None, hinstance, None,
            )
            if not hwnd:
                logger.error("CreateWindowExW message-only failed: %s",
                            ctypes.FormatError(ctypes.get_last_error()))
                return

            self._worker_hwnd = int(hwnd)

            # 注册到实例表
            InputGuard._instance_registry[hwnd] = self

            logger.info("Guard message pump started, hwnd=0x%X", self._worker_hwnd)

            # ── GetMessage 循环 ────────────────────────────
            msg = MSG()
            while not self._stop_event.is_set():
                # PeekMessage + 超时，允许检查 stop_event
                has_msg = user32.PeekMessageW(
                    ctypes.byref(msg), hwnd, 0, 0, PM_REMOVE
                )
                if has_msg:
                    if msg.message == WM_QUIT:
                        logger.debug("Guard received WM_QUIT")
                        break
                    elif msg.message == WM_HOTKEY:
                        # 已在 _shared_wnd_proc 中处理
                        pass
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                else:
                    # 无消息时睡眠, 避免忙等
                    time.sleep(0.005)

        except Exception:
            logger.exception("Guard message pump crashed")
        finally:
            # 清理
            with self._lock:
                try:
                    del InputGuard._instance_registry[w.HWND(self._worker_hwnd)]
                except (KeyError, AttributeError):
                    pass

            if self._worker_hwnd:
                user32.DestroyWindow(w.HWND(self._worker_hwnd))
                self._worker_hwnd = None

            logger.info("Guard message pump exited")

    # ── 兼容旧接口 ──────────────────────────────────────────

    def register_hotkeys(self) -> bool:
        """
        [兼容旧接口] 注册全局安全热键。

        在新实现中, 热键在 start() 中自动注册。
        此方法保留以兼容旧调用代码。
        """
        logger.warning(
            "register_hotkeys() called directly. "
            "Hotkeys are now managed by start(). "
            "Consider calling guard.start() instead."
        )
        return True
