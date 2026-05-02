"""核心抽象层: 输入适配器接口、感知适配器接口、安全哨兵"""
from game_auto_test.core.input import InputAdapter
from game_auto_test.core.perception import PerceptionResult, FrameSource
from game_auto_test.core.guard import InputGuard, GuardConfig, GuardState, GuardEvent

__all__ = [
    "InputAdapter",
    "PerceptionResult",
    "FrameSource",
    "InputGuard",
    "GuardConfig",
    "GuardState",
    "GuardEvent",
]
