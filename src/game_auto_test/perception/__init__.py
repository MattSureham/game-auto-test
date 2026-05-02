"""Perception modules: screen capture backends, L0-L4 perception layers."""
from game_auto_test.perception.l0_diff import L0FrameDiffer, DiffResult
from game_auto_test.perception.capture import GameCapture, MSSCapture, BitBltCapture

__all__ = [
    "L0FrameDiffer",
    "DiffResult",
    "GameCapture",
    "MSSCapture",
    "BitBltCapture",
]
