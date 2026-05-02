"""S1 Automation Loop - wires Perception, Decision, Execution, Guard."""
from __future__ import annotations
import logging, time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)

class LoopState(Enum):
    IDLE = auto()
    RUNNING = auto()
    PAUSED = auto()
    ERROR = auto()
    STOPPED = auto()

@dataclass
class LoopConfig:
    tick_rate_hz: float = 30.0
    max_consecutive_errors: int = 3
    perception_timeout_sec: float = 1.0
    execution_timeout_sec: float = 2.0
    auto_restart_on_error: bool = False

@runtime_checkable
class PerceptionSource(Protocol):
    def capture(self, hwnd: int | None = None): ...
    def perceive(self, frame) -> list: ...

@runtime_checkable
class InputSink(Protocol):
    def send_key(self, hwnd, vk_code, down, scan_code=None, timing_profile="human") -> bool: ...
    def send_mouse_click(self, hwnd, x, y, button="left", down=True, timing_profile="human") -> bool: ...

@runtime_checkable
class DecisionCore(Protocol):
    def decide(self, perception_results, blackboard) -> list: ...


class GameLoop:
    """
    S1 Automation Loop - the main closed-loop orchestrator.

    Pipeline: capture -> perceive -> decide -> execute -> guard.check -> repeat

    Usage:
        from game_auto_test.core.guard import InputGuard
        from game_auto_test.input.postmessage import PostMessageAdapter
        from game_auto_test.perception.capture import GameCapture
        from game_auto_test.engine.loop import GameLoop, LoopConfig

        guard = InputGuard(target_hwnd)
        guard.start()
        capture = GameCapture(backend="mss")
        adapter = PostMessageAdapter()

        loop = GameLoop(
            config=LoopConfig(tick_rate_hz=30),
            guard=guard,
            perception_source=capture,
            input_sink=adapter,
        )
        loop.run(target_hwnd)  # blocking call
    """

    def __init__(
        self,
        config: LoopConfig | None = None,
        guard = None,
        perception_source = None,
        input_sink = None,
        decision_core = None,
        behavior_callback = None,
    ):
        self.config = config or LoopConfig()
        self.guard = guard
        self.perception = perception_source
        self.input = input_sink
        self.decision = decision_core
        self._behavior = behavior_callback

        self._state: LoopState = LoopState.IDLE
        self._target_hwnd: int | None = None
        self._error_count: int = 0
        self._iteration_count: int = 0
        self._stats: dict[str, int] = {"iterations": 0, "errors": 0, "ticks": 0}

    # ── Properties ─────────────────────────────────────────────

    @property
    def state(self) -> LoopState:
        return self._state

    @property
    def stats(self) -> dict:
        return dict(self._stats)

    # ── Lifecycle ──────────────────────────────────────────────

    def run(self, target_hwnd: int | None = None) -> None:
        """Start the automation loop. Blocks until stop() or emergency."""
        if target_hwnd is not None:
            self._target_hwnd = target_hwnd
        elif self.guard is not None:
            self._target_hwnd = getattr(self.guard, "target_hwnd", None)

        if self._target_hwnd is None:
            logger.error("No target HWND available")
            self._state = LoopState.ERROR
            return

        if self.guard is not None and hasattr(self.guard, "start"):
            if getattr(self.guard, "state", None) == "STOPPED":
                self.guard.start()

        self._state = LoopState.RUNNING
        tick_period = 1.0 / self.config.tick_rate_hz
        logger.info("GameLoop started: hwnd=0x%X, tick=%dHz",
                   self._target_hwnd, int(self.config.tick_rate_hz))

        try:
            while self._state == LoopState.RUNNING:
                t_start = time.perf_counter()
                self._tick()
                self._iteration_count += 1
                self._stats["iterations"] += 1
                elapsed = time.perf_counter() - t_start
                sleep_time = tick_period - elapsed
                if sleep_time > 0:
                    time.sleep(sleep_time)
        except KeyboardInterrupt:
            logger.info("GameLoop interrupted by user")
            self._state = LoopState.STOPPED
        except Exception:
            logger.exception("GameLoop crashed")
            self._state = LoopState.ERROR
        finally:
            if self.guard is not None and hasattr(self.guard, "shutdown"):
                self.guard.shutdown()
            logger.info("GameLoop stopped: state=%s, iterations=%d",
                       self._state.name, self._iteration_count)

    def pause(self) -> None:
        if self._state == LoopState.RUNNING:
            self._state = LoopState.PAUSED
            logger.info("GameLoop paused")

    def resume(self) -> None:
        if self._state == LoopState.PAUSED:
            self._state = LoopState.RUNNING
            logger.info("GameLoop resumed")

    def stop(self) -> None:
        self._state = LoopState.STOPPED
        logger.info("GameLoop stop requested")

    def reset_stats(self) -> None:
        self._stats = {"iterations": 0, "errors": 0, "ticks": 0}
        self._error_count = 0
        self._iteration_count = 0

    # ── Internal Tick ──────────────────────────────────────────

    def _tick(self) -> None:
        """Single iteration of: guard check -> perceive -> decide -> execute."""
        hwnd = self._target_hwnd

        # 1. Guard: check safety, focus
        if self.guard is not None:
            if hasattr(self.guard, "is_safe_to_operate"):
                if not self.guard.is_safe_to_operate:
                    return  # paused or emergency
            if hasattr(self.guard, "check_focus"):
                self.guard.check_focus()

        # 2. Perceive: capture frame + run perception
        frame = None
        results = []
        if self.perception is not None:
            try:
                frame = self.perception.capture(hwnd)
            except Exception:
                logger.warning("Capture failed", exc_info=True)

        # 3. Decide: produce actions
        actions = []
        if self.decision is not None:
            try:
                actions = self.decision.decide(results, {})
            except Exception:
                logger.warning("Decision failed", exc_info=True)
        elif self._behavior is not None:
            try:
                actions = self._behavior(results)
            except Exception:
                logger.warning("Behavior callback failed", exc_info=True)

        # 4. Execute: dispatch actions
        if self.input is not None:
            for action in actions:
                try:
                    self._dispatch_action(action, hwnd)
                except Exception:
                    logger.warning("Action failed", exc_info=True)
                    self._error_count += 1
                    self._stats["errors"] += 1
                    if self._error_count >= self.config.max_consecutive_errors:
                        logger.error("Too many errors, stopping")
                        self._state = LoopState.ERROR
                        return
                else:
                    self._error_count = 0

        self._stats["ticks"] += 1

    def _dispatch_action(self, action, hwnd) -> None:
        """Execute a single action (dict or tuple format)."""
        if isinstance(action, dict):
            atype = action.get("type", "")
            if atype == "key":
                self.input.send_key(
                    hwnd, action["vk_code"], action.get("down", True),
                    timing_profile=action.get("timing", "human"))
            elif atype == "click":
                self.input.send_mouse_click(
                    hwnd, action["x"], action["y"],
                    button=action.get("button", "left"),
                    down=action.get("down", True),
                    timing_profile=action.get("timing", "human"))
            elif atype == "move":
                self.input.send_mouse_move(
                    hwnd, action["x"], action["y"],
                    timing_profile=action.get("timing", "human"))
            elif atype == "wait":
                time.sleep(action.get("duration", 0.1))
        elif isinstance(action, tuple) and len(action) >= 2:
            cmd, *args = action
            if cmd == "key":
                self.input.send_key(hwnd, args[0], True, timing_profile="human")
                self.input.send_key(hwnd, args[0], False, timing_profile="human")
            elif cmd == "click":
                self.input.send_mouse_click(hwnd, args[0], args[1])
            elif cmd == "wait":
                time.sleep(args[0] if args else 0.1)
