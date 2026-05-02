"""
S0 Recon Runner - orchestrates all T0.1-T0.6 tests and generates structured report.
Usage: python -m game_auto_test.recon.runner [--config config/default.yaml] [--output report.json]
"""
import json, logging, sys, time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

@dataclass
class ReconReport:
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
    environment: dict = field(default_factory=dict)
    t01_result: dict | None = None
    t02_result: dict | None = None
    t03_result: dict | None = None
    t04_result: dict | None = None
    t05_result: dict | None = None
    t06_result: dict | None = None
    overall_status: str = "incomplete"
    recommendations: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self):
        return {"report": "S0 Technical Reconnaissance", "timestamp": self.timestamp,
                "environment": self.environment,
                "results": {"T0.1_window": self.t01_result, "T0.2_keyboard": self.t02_result,
                             "T0.3_mouse": self.t03_result, "T0.4_capture": self.t04_result,
                             "T0.5_guard": self.t05_result, "T0.6_virtual": self.t06_result},
                "overall_status": self.overall_status,
                "recommendations": self.recommendations, "errors": self.errors}

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, default=str)

def _result_to_dict(result):
    if result is None: return None
    if hasattr(result, "__dict__"):
        d = {}
        for k, v in result.__dict__.items():
            if hasattr(v, "value"): d[k] = str(v)
            elif isinstance(v, (int, float, str, bool, list, dict, type(None))): d[k] = v
            else: d[k] = str(v)
        return d
    return {"raw": str(result)}

def run_s0_recon(config=None):
    if config is None: config = {}
    report = ReconReport()
    report.environment = {
        "python_version": sys.version, "platform": sys.platform,
        "game_title_keywords": config.get("game", {}).get("title_keywords", ["MingChao", "Wuthering"]),
        "game_process_names": config.get("game", {}).get("process_names", ["WutheringWaves.exe"]),
    }
    logger.info("=" * 60)
    logger.info("S0 TECHNICAL RECONNAISSANCE STARTED")
    logger.info("=" * 60)

    # T0.1: Window Discovery
    logger.info("\n>>> T0.1: Window Discovery")
    try:
        from game_auto_test.recon.t0_1_window import run_t01
        t01 = run_t01(title_keywords=report.environment["game_title_keywords"],
                       process_names=report.environment["game_process_names"])
        report.t01_result = _result_to_dict(t01)
        logger.info("T0.1: %s", t01.summary())
        if not t01.found:
            report.overall_status = "blocked"
            report.errors.append("T0.1 failed: no game window found. Cannot proceed.")
            return report
        target_hwnd = t01.windows[0]["hwnd"]
        report.environment["target_hwnd"] = f"0x{target_hwnd:X}"
    except Exception as e:
        report.errors.append(f"T0.1 error: {e}")
        logger.exception("T0.1 failed")
        report.overall_status = "blocked"
        return report

    # T0.2: Keyboard Input
    logger.info("\n>>> T0.2: Keyboard Input")
    try:
        from game_auto_test.recon.t0_2_keyboard import run_t02
        t02 = run_t02(hwnd=target_hwnd)
        report.t02_result = _result_to_dict(t02)
        logger.info("T0.2: %s", t02.summary())
        report.recommendations.append(f"Input: {t02.recommendation}")
    except Exception as e:
        logger.exception("T0.2 failed")
        report.errors.append(f"T0.2 error: {e}")

    # T0.3: Mouse Input
    logger.info("\n>>> T0.3: Mouse Input")
    try:
        from game_auto_test.recon.t0_3_mouse import run_t03
        t03 = run_t03(hwnd=target_hwnd)
        report.t03_result = _result_to_dict(t03)
        logger.info("T0.3: %s", t03.summary())
    except Exception as e:
        logger.exception("T0.3 failed")
        report.errors.append(f"T0.3 error: {e}")

    # T0.4: Screen Capture
    logger.info("\n>>> T0.4: Screen Capture")
    try:
        from game_auto_test.recon.t0_4_capture import run_t04
        t04 = run_t04(hwnd=target_hwnd)
        report.t04_result = _result_to_dict(t04)
        logger.info("T0.4: %s", t04.summary())
        report.recommendations.append(f"Capture: {t04.recommendation}")
    except Exception as e:
        logger.exception("T0.4 failed")
        report.errors.append(f"T0.4 error: {e}")

    # T0.5: Input Guard (Claude Code)
    logger.info("\n>>> T0.5: Input Guard")
    try:
        from game_auto_test.recon.t0_5_guard import run_t05
        t05 = run_t05(target_hwnd=target_hwnd)
        report.t05_result = _result_to_dict(t05)
        logger.info("T0.5: %s", t05.summary())
        report.recommendations.append(f"Guard: {t05.recommendation}")
    except Exception as e:
        logger.exception("T0.5 failed")
        report.errors.append(f"T0.5 error: {e}")

    # T0.6: Virtual Desktop (Claude Code)
    logger.info("\n>>> T0.6: Virtual Desktop")
    try:
        from game_auto_test.recon.t0_6_virtual import run_t06
        t06 = run_t06(target_hwnd=target_hwnd)
        report.t06_result = _result_to_dict(t06)
        logger.info("T0.6: %s", t06.summary())
        report.recommendations.append(f"VirtualDesktop: {t06.recommendation}")
    except Exception as e:
        logger.exception("T0.6 failed")
        report.errors.append(f"T0.6 error: {e}")

    if not report.errors:
        report.overall_status = "completed"
    elif any(e.startswith("T0.1") for e in report.errors):
        report.overall_status = "blocked"
    else:
        report.overall_status = "partial"

    logger.info("\n" + "=" * 60)
    logger.info("S0 RECON COMPLETE - Status: %s", report.overall_status)
    return report

def main():
    import argparse
    parser = argparse.ArgumentParser(description="S0 Technical Reconnaissance Runner")
    parser.add_argument("--config", type=str, default=None, help="Path to YAML config file")
    parser.add_argument("--output", type=str, default=None, help="Output JSON report path")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose logging")
    args = parser.parse_args()
    from game_auto_test.utils.logging_setup import setup_logging
    level = logging.DEBUG if args.verbose else logging.INFO
    setup_logging(level=level)
    cfg = {}
    if args.config:
        import yaml
        with open(args.config, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    report = run_s0_recon(cfg)
    json_output = report.to_json()
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json_output, encoding="utf-8")
        logger.info("Report written to %s", args.output)
    else:
        print(json_output)
    if report.overall_status == "blocked": sys.exit(2)
    elif report.errors: sys.exit(1)
    else: sys.exit(0)

if __name__ == "__main__":
    main()
