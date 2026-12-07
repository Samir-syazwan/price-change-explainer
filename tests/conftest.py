import sys
from pathlib import Path

# Let the tests import the 'pce' package from src/ without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
