"""
感知适配器协议 — 所有感知层 (L0-L4) 的统一输出接口

设计原则:
- 所有感知层返回统一的 PerceptionResult 结构
- 决策层不关心数据来自哪个感知层——只消费统一接口
- 每层可附带专属 metadata (如 L3 存类别标签, L2 存模板名)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable
import time


@dataclass
class PerceptionResult:
    """
    所有感知层的统一输出结构。

    字段说明:
    - layer: 感知层标识 ("L0" | "L1" | "L2" | "L3" | "L4")
    - timestamp: 感知发生的时间戳 (time.perf_counter())
    - regions_of_interest: 关注区域列表 [(x, y, w, h), ...] (可能为空)
    - confidence: 置信度 0.0~1.0
    - metadata: 层专属数据 (L3 存类别标签, L2 存模板名, L0 存变化区域等)
    - frame_hash: 关联的原始帧标识 (可选，用于跟踪)
    """

    layer: str
    timestamp: float = field(default_factory=time.perf_counter)
    regions_of_interest: list[tuple[int, int, int, int]] = field(default_factory=list)
    confidence: float = 0.0
    metadata: dict = field(default_factory=dict)
    frame_hash: str = ""

    @property
    def is_actionable(self) -> bool:
        """是否触发行为树条件节点"""
        return self.confidence >= 0.5

    @property
    def has_regions(self) -> bool:
        """是否检测到关注区域"""
        return len(self.regions_of_interest) > 0


@runtime_checkable
class FrameSource(Protocol):
    """
    帧源协议 — 截屏后端统一接口。

    所有截屏方式 (mss, BitBlt, DXGI) 实现此协议。
    """

    def capture(self, hwnd: int | None = None) -> "numpy.ndarray | None":
        """
        捕获一帧。

        Args:
            hwnd: 目标窗口句柄 (None=全屏/主显示器)

        Returns:
            numpy 数组 (H, W, 3) BGR 格式，失败返回 None
        """
        ...

    @property
    def name(self) -> str:
        """后端名称"""
        ...

    @property
    def capture_latency_ms(self) -> float:
        """最近一次截屏延迟 (ms)"""
        ...
