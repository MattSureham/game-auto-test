# Game-Auto-Test - Game Automation Testing Framework (S0 Technical Reconnaissance)

A modular game automation system designed for UE4/UE5 games (MingChao/Wuthering Waves, YiHuan, etc.).
Automates tedious grinding tasks: material collection, combat, repetitive operations.

## Architecture

```
Perception (L0-L4)  -->  Decision (BT+FSM)  -->  Execution (PostMessage)
         |                       |                       |
    L0: Frame diff          Behavior Tree          PostMessage (primary)
    L1: Pixel threshold     State Machine          SendInput (fallback)
    L2: Template match      Error Recovery         Interception (TBD)
    L3: YOLO detection
    L4: Cloud diagnosis
```

## Quick Start

### Prerequisites
- Windows 10/11
- Python 3.11+
- Target game running in a visible window

### Install
```bash
cd workspace/auth-build
pip install -e .
```

### Run S0 Reconnaissance
```bash
python -m game_auto_test.recon.runner --verbose
```

Or with config:
```bash
python -m game_auto_test.recon.runner --config config/default.yaml --output recon_report.json
```

## S0 Reconnaissance Tests

| Test | Purpose | Owner |
|------|---------|-------|
| T0.1 | Window discovery | Claude Code |
| T0.2 | Keyboard input (PostMessage) | Claude Code |
| T0.3 | Mouse input verification | Claude Code |
| T0.4 | Screen capture comparison | Claude Code |
| T0.5 | Input Guard (safety) | DeepSeek V4 Pro |
| T0.6 | Virtual desktop test | DeepSeek V4 Pro |

## Project Structure

```
auth-build/
  pyproject.toml          # Project configuration
  README.md               # This file
  config/default.yaml     # Default recon config
  src/game_auto_test/
    core/                 # Core interfaces
      input.py            # InputAdapter Protocol
      perception.py       # PerceptionResult, FrameSource Protocol
      guard.py            # InputGuard safety sentinel
    input/                # Input injection
      postmessage.py      # PostMessage adapter (primary)
      sendinput.py        # SendInput adapter (fallback)
      scan_codes.py       # Scan code mapping, lParam construction
      timings.py          # Human-like timing controller
    perception/           # Screen capture & perception
      capture.py          # Multi-backend screen capture (mss, BitBlt)
      l0_diff.py          # L0 frame differencing
    recon/                # S0 reconnaissance tests
      t0_1_window.py      # T0.1: window discovery
      t0_2_keyboard.py    # T0.2: keyboard verification
      t0_3_mouse.py       # T0.3: mouse verification
      t0_4_capture.py     # T0.4: capture comparison
      runner.py           # Recon orchestrator
    utils/                # Utilities
      win32_helpers.py    # Win32 API wrappers
      logging_setup.py    # Logging configuration
  tests/                  # Unit tests
  scripts/                # Helper scripts
  docs/                   # Documentation
```

## Development Roadmap

| Phase | Scope | Perception |
|-------|-------|------------|
| S0 | Technical reconnaissance | L0 only |
| S1 | Minimal closed loop (walk) | L0 + L1 |
| S2 | Single-task autonomy (collect) | + L2 template |
| S3 | Combat behavior (fight) | + L3 YOLO |
| S4 | Long-term grinding | + L4 cloud |
| S5 | User tools (studio) | All layers |

## Key Design Decisions

- **PostMessage first**: Direct HWND targeting, no global input interference
- **Python (S0-S2) + Rust (S3+)**: Fast prototyping, then perf-critical paths in Rust
- **L0-L4 perception layers**: Incremental complexity, each layer independently testable
- **Adaptive thresholds**: L0 noise floor calibration for robust change detection
- **Human-like timing**: Truncated normal distribution delays, Poisson burst patterns

## Anti-Detection

- PostMessage bypasses RIT-layer hooks (most anti-cheat systems)
- Randomized operation intervals (truncated normal distribution)
- Bezier curve mouse paths (S1+)
- Process name obfuscation
- Dynamic perception frequency

## License

MIT
