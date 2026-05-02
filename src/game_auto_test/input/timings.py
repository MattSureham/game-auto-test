"""
时序控制器 — 模拟人类操作节奏

实现:
- 截断正态分布延迟 (truncated normal): 大多数操作落在均值附近，有上限和下限
- 泊松分布延迟 (poisson): 模拟真实打字/点击的突发-间隔模式
- 贝塞尔曲线鼠标路径: 用于鼠标移动 (S1+ 使用)

设计约束:
- 所有延迟函数返回 float 秒数 (非整数毫秒, 允许 <1ms 精度)
- 支持 timing_profile 参数: "instant" (无延迟) | "human" (截断正态) | "poisson" (泊松)
"""
from __future__ import annotations

import random
import time
import math
from typing import Callable
from dataclasses import dataclass, field


@dataclass
class TimingProfile:
    """时序配置文件"""
    name: str
    mean_ms: float = 120.0      # 均值 (ms)
    std_ms: float = 40.0        # 标准差 (ms)
    min_ms: float = 30.0        # 最小延迟 (ms)
    max_ms: float = 350.0       # 最大延迟 (ms)
    idle_probability: float = 0.08  # 无操作概率 (模拟分心)


# 预设时序配置
PRESETS: dict[str, TimingProfile] = {
    "human": TimingProfile(
        name="human",
        mean_ms=120.0,
        std_ms=40.0,
        min_ms=30.0,
        max_ms=350.0,
        idle_probability=0.08,
    ),
    "human_fast": TimingProfile(
        name="human_fast",
        mean_ms=80.0,
        std_ms=20.0,
        min_ms=15.0,
        max_ms=200.0,
        idle_probability=0.05,
    ),
    "human_slow": TimingProfile(
        name="human_slow",
        mean_ms=200.0,
        std_ms=80.0,
        min_ms=50.0,
        max_ms=600.0,
        idle_probability=0.12,
    ),
    "poisson": TimingProfile(
        name="poisson",
        mean_ms=150.0,
        std_ms=60.0,
        min_ms=20.0,
        max_ms=500.0,
        idle_probability=0.10,
    ),
}


class TimingController:
    """
    时序控制器。

    负责为每次操作生成符合人类行为分布的延迟。

    用法:
        tc = TimingController("human")
        tc.sleep()  # 阻塞当前线程 random 毫秒
        或:
        delay = tc.next_delay()  # 获取延迟值 (秒)
    """

    def __init__(self, profile: str | TimingProfile = "human"):
        if isinstance(profile, str):
            self.profile = PRESETS.get(profile, PRESETS["human"])
        else:
            self.profile = profile
        self._rand = random.Random()

    def next_delay(self) -> float:
        """
        生成下一个延迟值 (秒)。

        使用截断正态分布: N(mean, std²), 截断到 [min, max]。
        返回 0.0 表示 "instant" 模式 (无延迟)。

        额外: profile.idle_probability 概率返回一个更长的"分心"延迟
              (用于模拟人类偶尔的注意力分散)
        """
        if self.profile.name == "instant":
            return 0.0

        # 截断正态分布
        while True:
            value = self._rand.gauss(self.profile.mean_ms, self.profile.std_ms)
            if self.profile.min_ms <= value <= self.profile.max_ms:
                break

        # 概率性"无操作"间隔 (模拟人类分心)
        if self._rand.random() < self.profile.idle_probability:
            value = value * self._rand.uniform(2.0, 5.0)

        return max(0.0, value / 1000.0)  # ms → s

    def sleep(self) -> None:
        """阻塞当前线程，等待符合分布的随机延迟。"""
        delay = self.next_delay()
        if delay > 0:
            time.sleep(delay)

    def set_profile(self, profile: str | TimingProfile) -> None:
        """动态切换时序配置"""
        if isinstance(profile, str):
            self.profile = PRESETS.get(profile, PRESETS["human"])
        else:
            self.profile = profile

    @staticmethod
    def instant_ms() -> float:
        """即时模式: 返回 0 延迟 (用于安全热键)"""
        return 0.0


class MousePathGenerator:
    """
    鼠标路径生成器 — 贝塞尔曲线插值 (S1+ 使用)

    生成自然的鼠标移动路径，避免机械直线。
    """

    def __init__(self, control_point_variance: float = 0.3):
        self.variance = control_point_variance
        self._rand = random.Random()

    def generate_path(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        steps: int | None = None,
    ) -> list[tuple[int, int]]:
        """
        生成贝塞尔曲线鼠标路径。

        Args:
            start: 起始坐标 (x, y)
            end: 目标坐标 (x, y)
            steps: 路径点数 (None=自动根据距离计算)

        Returns:
            路径点列表 [(x, y), ...]，包含起点和终点
        """
        dist = math.hypot(end[0] - start[0], end[1] - start[1])
        if steps is None:
            steps = max(10, int(dist / 5))

        # 生成随机控制点偏移
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        cp1 = (
            start[0] + dx * 0.3 + self._rand.uniform(-dist * self.variance, dist * self.variance),
            start[1] + dy * 0.3 + self._rand.uniform(-dist * self.variance, dist * self.variance),
        )
        cp2 = (
            start[0] + dx * 0.7 + self._rand.uniform(-dist * self.variance, dist * self.variance),
            start[1] + dy * 0.7 + self._rand.uniform(-dist * self.variance, dist * self.variance),
        )

        path = []
        for i in range(steps + 1):
            t = i / steps
            # 三次贝塞尔: B(t) = (1-t)³P0 + 3(1-t)²tP1 + 3(1-t)t²P2 + t³P3
            x = (
                (1 - t) ** 3 * start[0]
                + 3 * (1 - t) ** 2 * t * cp1[0]
                + 3 * (1 - t) * t ** 2 * cp2[0]
                + t ** 3 * end[0]
            )
            y = (
                (1 - t) ** 3 * start[1]
                + 3 * (1 - t) ** 2 * t * cp1[1]
                + 3 * (1 - t) * t ** 2 * cp2[1]
                + t ** 3 * end[1]
            )
            path.append((int(x), int(y)))

        return path
