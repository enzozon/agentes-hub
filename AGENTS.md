# agentes-hub — instruções para agentes

- Scripts em bash (`set -euo pipefail`) e Python 3.12 (`bin/agents-dash.py`, `bin/claude-statusline`). Nada de dependências globais: o painel roda com `uv run --script` (PEP 723).
- Validação local antes do PR: `shellcheck -S warning bin/* scripts/*.sh install.sh .githooks/*` (exceto `.py`), `uvx ruff check bin/agents-dash.py bin/claude-statusline`, `python3 -m py_compile bin/agents-dash.py bin/claude-statusline`.
- O painel lê arquivos locais e consulta o `gh` **só leitura, com cache** (PRs/CI e Project, pedido do usuário). Nunca leia `.credentials.json`, `~/.codex/auth.json`, tokens do agy, `.env*` ou `~/.config/secrets/**`.
- Fluxo: branch `feat/<issue>-<slug>` → PR → `ci` verde + revisão do Codex → `gh pr merge --auto --squash --delete-branch`. Nunca push na `main`, nunca `--force`, nunca `--admin`.
- Depois do merge: `git switch main && git pull` (o hook atualiza o espelho no Windows).
