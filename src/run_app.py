"""Entry point: `python src/run_app.py`, and the script PyInstaller turns into the .exe."""
import sys

from pce.launcher import main

if __name__ == "__main__":
    sys.exit(main())
