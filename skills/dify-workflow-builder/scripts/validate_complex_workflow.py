from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from build_minimal_workflow import resolve_cli_command


def main() -> int:
    skill_root = Path(__file__).resolve().parents[1]
    command_prefix, cwd = resolve_cli_command(skill_root)

    command = [
        *command_prefix,
        "validate-complex-capability-workflow",
        "--json",
        *sys.argv[1:],
    ]

    completed = subprocess.run(
        command,
        cwd=cwd,
        text=True,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
