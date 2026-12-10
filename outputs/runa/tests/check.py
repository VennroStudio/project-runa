"""Run Project Runa's offline checks from any directory."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

TESTS = Path(__file__).resolve().parent
PROJECT = TESTS.parents[2]


def run(command, **kwargs):
    print("+", *command, flush=True)
    subprocess.run(command, cwd=PROJECT, check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Run the Python and GJS suites only.")
    parser.add_argument("--webkit", action="store_true", help="Also test GTK, WebKit and MCP on a private X display.")
    options = parser.parse_args()
    run([sys.executable, "-m", "unittest", "discover", "-s", str(TESTS)])
    for name in ("brush_slip", "model_faces", "voice_at_desk", "work_card_meshes", "work_finishes"):
        run(["gjs", str(TESTS / f"{name}.js")])
    if not options.quick:
        run([sys.executable, str(TESTS / "render_smoke.py")])
    if options.webkit:
        run(["xvfb-run", "-a", "dbus-run-session", "--", sys.executable, str(TESTS / "smoke_voice.py")],
            env={**os.environ, "RUNA_PRIVATE_DISPLAY": "1"})


if __name__ == "__main__":
    main()
