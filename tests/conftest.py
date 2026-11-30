import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
for d in (RAIZ / "bin", RAIZ / "painel"):
    sys.path.insert(0, str(d))

import importlib.util  # noqa: E402
import io  # noqa: E402

from rich.console import Console  # noqa: E402


def _carrega_agents_dash():
    spec = importlib.util.spec_from_file_location("agents_dash", RAIZ / "bin" / "agents-dash.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agents_dash"] = mod
    spec.loader.exec_module(mod)
    return mod


agents_dash = _carrega_agents_dash()  # `from conftest import agents_dash` ou `import agents_dash`


def render_texto(renderable, largura: int = 80) -> str:
    con = Console(width=largura, record=True, file=io.StringIO())
    con.print(renderable)
    return con.export_text()
