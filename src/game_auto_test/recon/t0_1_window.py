"""
T0.1 — Window Discovery

Objective: Find the target game window and record its properties.

Tests:
- Enumerate all visible windows
- Match by title substring and process name
- Record HWND, dimensions, PID, window class
- Verify window is valid and accessible

Output: Window info dict or None if not found.
"""
from __future__ import annotations

import logging
import json
from dataclasses import dataclass, field

from game_auto_test.utils.win32_helpers import (
    find_window_by_title,
    find_window_by_process,
    dump_window_info,
)

logger = logging.getLogger(__name__)


@dataclass
class T01Result:
    """T0.1 test result."""
    passed: bool
    found: bool
    windows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recommendation: str = ""

    def summary(self) -> str:
        if not self.found:
            return "NO WINDOW FOUND: No matching game window detected."
        return (
            f"FOUND {len(self.windows)} window(s): "
            + ", ".join(
                f"0x{w['hwnd']:X} ({w.get('title', '?')}, "
                f"{w.get('client_size', '?')})"
                for w in self.windows
            )
        )


def run_t01(
    title_keywords: list[str] | None = None,
    process_names: list[str] | None = None,
) -> T01Result:
    """
    Run T0.1 window discovery test.

    Args:
        title_keywords: List of substrings to match in window titles.
                        Default: ["鸣潮", "异环", "Wuthering"]
        process_names: List of process names to match.
                       Default: ["WutheringWaves.exe"]

    Returns:
        T01Result with all discovered windows and their properties.
    """
    if title_keywords is None:
        title_keywords = ["鸣潮", "异环", "Wuthering", "wuthering"]
    if process_names is None:
        process_names = ["WutheringWaves.exe", "Client-Win64-Shipping.exe"]

    result = T01Result(passed=False, found=False)
    seen_hwnds: set[int] = set()

    # Search by title
    logger.info("T0.1: Searching by title keywords: %s", title_keywords)
    for keyword in title_keywords:
        matches = find_window_by_title(keyword)
        for hwnd, title, cls in matches:
            if hwnd not in seen_hwnds:
                info = dump_window_info(hwnd)
                result.windows.append(info)
                seen_hwnds.add(hwnd)
                logger.info("  Found by title '%s': 0x%X '%s' (class=%s)", keyword, hwnd, title, cls)

    # Search by process name
    logger.info("T0.1: Searching by process names: %s", process_names)
    for proc_name in process_names:
        matches = find_window_by_process(proc_name)
        for hwnd, title, pid in matches:
            if hwnd not in seen_hwnds:
                info = dump_window_info(hwnd)
                result.windows.append(info)
                seen_hwnds.add(hwnd)
                logger.info("  Found by process '%s': 0x%X '%s' (PID=%d)", proc_name, hwnd, title, pid)

    result.found = len(result.windows) > 0
    result.passed = result.found

    if result.found:
        result.recommendation = (
            f"Use HWND 0x{result.windows[0]['hwnd']:X} as the primary target. "
            f"Window class: {result.windows[0].get('class_name', 'unknown')}. "
            f"Verify visibility and non-minimized state before proceeding."
        )
    else:
        result.errors.append(
            "No matching game window found. Ensure the game is running and "
            "the window title contains one of the expected keywords."
        )
        result.recommendation = (
            "Run the game first, then re-run T0.1. "
            "If the game uses a custom window title, add it to title_keywords."
        )

    return result


if __name__ == "__main__":
    from game_auto_test.utils.logging_setup import setup_logging
    setup_logging(level=logging.DEBUG)

    res = run_t01()
    print("\n" + "=" * 60)
    print("T0.1 RESULT:", res.summary())
    if res.windows:
        print(json.dumps(res.windows[0], indent=2, ensure_ascii=False, default=str))
    if res.errors:
        for e in res.errors:
            print(f"  ERROR: {e}")
    print("Recommendation:", res.recommendation)
