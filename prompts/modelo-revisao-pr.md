# Revisão do PR #<n> — <título>

Revise o PR #<n> do repositório `<owner>/<repo>` contra a `main` e corrija o que for pequeno.

- Worktree da branch: `<repo>/.worktrees/<id>` (branch `<branch>`). Trabalhe só aí.
- Veja o diff com `gh pr diff <n>` (ou `git -C <worktree> diff origin/main...HEAD`) e leia só os trechos necessários.
- Procure: bugs de lógica, casos de borda, erros de tipo, testes faltando para regra nova, vazamento de dado pessoal em log, segredos, quebra de RLS/permissão, acessibilidade em telas.
- **Corrija você mesmo** só o que for pequeno e óbvio (≤ ~20 linhas, sem regra de negócio, sem segurança/RLS/migração) **e** que seja bug real, violação da spec ou teste faltando — estilo e preferência não se corrigem, só viram `OBS`. Rode `<comando de teste>` e faça **um commit por correção** na branch do worktree (`fix(review): ...`), para o orquestrador poder reverter o que rejeitar na triagem. **Nunca push.**
- **Não corrija** o resto: descreva para o orquestrador delegar.
- Não altere nada fora do worktree. Nunca leia `.env*` nem `~/.config/secrets`.

Resultado (máx. 30 linhas), neste formato:
```
## PR #<n>
VEREDITO: OK | CORRIGIDO | PRECISA DELEGAR
CORRIGIDO: <sha> <arquivo:linha> <o que mudou>   (uma linha por commit)
DELEGAR: <codex|agy|claude> | <arquivo:linha> | <problema> | <correção esperada>
OBS: <pontos menores, sem ação>
```
