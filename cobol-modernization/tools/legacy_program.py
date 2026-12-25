"""Compile and run the real COBOL program."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
SOURCE = PROJECT / "legacy" / "PRMRATE.cbl"
BINARY = PROJECT / "build" / "prmrate"


def cobol_available() -> bool:
    """Tell whether the GnuCOBOL compiler is installed."""
    return shutil.which("cobc") is not None


def compile_legacy() -> Path:
    """Compile PRMRATE and return the path of the program."""
    BINARY.parent.mkdir(exist_ok=True)
    subprocess.run(["cobc", "-x", "-std=ibm", "-o", str(BINARY), str(SOURCE)], check=True)
    return BINARY


def run_legacy(policies: Path, rated: Path, report: Path) -> None:
    """Run the compiled program. File names are passed the way a job card would."""
    env = os.environ | {
        "DD_POLIN": str(policies),
        "DD_RATEOUT": str(rated),
        "DD_RPTOUT": str(report),
    }
    subprocess.run([str(BINARY)], check=True, env=env)
