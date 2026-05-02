"""
输入适配器协议 — PostMessage / SendInput / Interception 统一接口

设计原则:
- Protocol 类而非 ABC: S0-S2 用 Python duck typing，避免 FFI 开销
- 所有后端实现相同的接口签名，调用方无需关心具体后端
- timing_profile 参数支持 "instant" | "human" | "poisson" 时序策略注入
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class InputAdapter(Protocol):
    """
    输入适配器协议。

    所有输入后端 (PostMessage, SendInput, Interception) 必须实现此接口。
    调用方通过此 Protocol 操作，不依赖具体实现类。
    """

    def send_key(
        self,
        hwnd: int,
        vk_code: int,
        down: bool,
        scan_code: int | None = None,
        timing_profile: str = "human",
    ) -> bool:
        """
        向目标窗口发送单个按键事件。

        Args:
            hwnd: 目标窗口句柄
            vk_code: 虚拟键码 (VK_W, VK_SPACE 等)
            down: True=按下, False=释放
            scan_code: 硬件扫描码 (可选，None 时用 MapVirtualKey 自动获取)
            timing_profile:
                "instant" — 立即投递，无延迟 (用于安全热键/Safety Guard)
                "human"   — 截断正态分布延迟，模拟人类按键
                "poisson" — 泊松分布延迟，模拟真实打字节奏

        Returns:
            True 表示消息已成功投递到目标窗口的消息队列
        """
        ...

    def send_mouse_click(
        self,
        hwnd: int,
        x: int,
        y: int,
        button: str = "left",
        down: bool = True,
        timing_profile: str = "human",
    ) -> bool:
        """
        向目标窗口客户区坐标发送鼠标点击。

        Args:
            hwnd: 目标窗口句柄
            x, y: 客户区坐标 (client coordinates)
            button: "left" | "right" | "middle"
            down: True=按下, False=释放
            timing_profile: 时序策略
        """
        ...

    def send_mouse_move(
        self,
        hwnd: int,
        x: int,
        y: int,
        absolute: bool = False,
        timing_profile: str = "human",
    ) -> bool:
        """
        向目标窗口发送鼠标移动。

        Args:
            hwnd: 目标窗口句柄
            x, y: 客户区坐标
            absolute: True=绝对坐标 (需配合 MOUSEEVENTF_ABSOLUTE)
            timing_profile: 时序策略
        """
        ...

    @property
    def name(self) -> str:
        """适配器名称，用于日志和调试。"""
        ...

    def verify_connectivity(self, hwnd: int) -> bool:
        """
        验证与目标窗口的连通性。

        检查: 窗口句柄有效? 消息队列可访问? 进程未冻结?
        返回: True 表示连通正常
        """
        ...
