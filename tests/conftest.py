import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
for d in (RAIZ / "bin", RAIZ / "painel"):
    sys.path.insert(0, str(d))
