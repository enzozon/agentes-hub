"""Listas do Enzo (.orq/testar-crm.md e .orq/pendencias-enzo.md): bloco da retomada, conferência da troca e da publicação.

Só lê as listas; o que grava é a cópia delas em .orq/fila-copias/. Projeto sem os arquivos: não faz nada."""
import re
import subprocess

TESTAR, PENDENCIAS, HISTORICO = "testar-crm.md", "pendencias-enzo.md", "FILA-historico.md"
ID = r"(?:[A-Za-z]{0,3}\d+[a-z]?)"


def _secao(md, titulo, *, opcional=False):
    m = re.search(rf"^## {titulo}[^\n]*\n(.*?)(?=^## |\Z)", md, re.M | re.S)
    if not m:
        if opcional:
            return ""
        raise ValueError(f"sem a seção {titulo}")
    return m[1]


def _total(md, regra):
    m = re.search(regra, md)
    if not m:
        raise ValueError("sem o total no cabeçalho")
    return int(m[1])


def le_testar(md):
    itens = {}
    for bloco in re.split(r"^### ", _secao(md, "Para testar"), flags=re.M)[1:]:
        m = re.match(rf"({ID}) · (.+)", bloco)
        if not m:
            raise ValueError("item sem número")
        link = re.search(r"^- Link: (\S+)", bloco, re.M)
        itens[m[1]] = (m[2].strip(), link[1] if link else "sem link", bool(re.search(r"^- .*Situação: com erro", bloco, re.M)))
    espera = re.findall(rf"^- \**({ID})\b", _secao(md, "Espera uma data", opcional=True), re.M)
    saber = _secao(md, "Publicado, só", opcional=True)
    return {"itens": itens, "espera": espera, "saber": saber,
            "cabecalho": (_total(md, r"Faltam? (\d+) para testar"), _total(md, r"(\d+) esperando"), _total(md, r"(\d+) com erro"))}


def le_pendencias(md):
    titulos = re.findall(r"^### (.+)", _secao(md, "Decidir agora"), re.M)
    return {"titulos": titulos, "total": _total(md, r"Total: (\d+) para decidir agora")}


def _le(orq, nome, leitor):
    """(dados, None), (None, motivo) se não deu para ler, ou (None, None) se o projeto não tem o arquivo."""
    try:
        return leitor((orq / nome).read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, None
    except Exception as erro:  # as listas nunca derrubam a troca
        return None, f"não consegui ler .orq/{nome} ({erro if isinstance(erro, ValueError) else type(erro).__name__})"


def bloco(orq):
    """Trecho da retomada com o que o Enzo precisa ver, pronto para copiar. "" se o projeto não tem as listas."""
    linhas = []
    t, falha = _le(orq, TESTAR, le_testar)
    if t:
        md = (orq / TESTAR).read_text(encoding="utf-8")
        faltam, esperando, erros = t["cabecalho"]
        linhas.append(f"Para você testar: faltam {faltam} · {esperando} esperando data · {erros} com erro")
        citados = re.search(r"^\*\*Os 5 primeiros:\*\*(.+)", md, re.M)
        primeiros = [i for i in re.findall(ID, citados[1] if citados else "") if i in t["itens"]][:5] or list(t["itens"])[:5]
        linhas += [f"- {i} · {t['itens'][i][0]} — {t['itens'][i][1]}" for i in primeiros]
        como = re.search(r"^Responder: .+", md, re.M)
        linhas.append(como[0] if como else "Responder: `ok <número>` ou `erro <número>: o que houve`.")
    elif falha:
        linhas.append(f"Para você testar: {falha}; abra o arquivo e resuma à mão.")
    p, falha = _le(orq, PENDENCIAS, le_pendencias)
    if p:
        linhas += ["", f"Para decidir agora: {p['total']}", *(f"- {x}" for x in p["titulos"])]
    elif falha:
        linhas += ["", f"Para decidir agora: {falha}; abra o arquivo e resuma à mão."]
    if not linhas:
        return ""
    return ("\n\nNa PRIMEIRA mensagem ao Enzo, antes de seguir o trabalho, mostre o bloco abaixo:\n\n```\n"
            + "\n".join(linhas).strip() + "\n```")


def _base(nome):
    """Nome da cópia. A do histórico não pode começar por "FILA-": seria lida como cópia da FILA."""
    return "historico" if nome == HISTORICO else nome[:-3]


def copia(orq, data, mascara):
    """Guarda as duas listas e o histórico com a mesma data da cópia da FILA. Falha aqui não impede a troca."""
    for nome in (TESTAR, PENDENCIAS, HISTORICO):
        try:
            texto = (orq / nome).read_text(encoding="utf-8", errors="replace")
            destino = orq / "fila-copias" / f"{_base(nome)}-{data}.md"
            destino.write_text(mascara(texto), encoding="utf-8")
        except OSError:
            pass


def _ultima(orq, nome):
    return max((orq / "fila-copias").glob(f"{_base(nome)}-*-*-*.md"), default=None)


def _ids_iniciais(texto):
    item = rf"#?{ID}\b(?![/–-]\d)"
    ids = re.match(rf"{item}(?:(?:,\s*|\s+e\s+){item})*", texto.strip(" *"))
    return re.findall(ID, ids[0]) if ids else []


def _registros(texto, para_testar):
    """Baixas registradas em linhas do histórico, vinculadas ao item ou à lista anterior."""
    registros = set()
    acao = r"(?:ok|cancelad[oa]s?|cancelamento|ciente)"
    for ln in texto.splitlines():
        col = ln[1:].split("|")
        if ln.startswith("|") and len(col) >= 4:
            ids = _ids_iniciais(col[1])
            motivo = col[3]
            if re.fullmatch(r'\s*[*`"“”]*ok\s+todos[*`"“”]*\s*', col[2], re.I):
                motivo = "ok todos"
        else:
            bullet = re.match(r"^-\s+(?:\d{1,2}/\d{1,2}(?:/\d{4})?(?: \d{1,2}h\d{2})?:\s*)?(.*)", ln)
            if not bullet:
                continue
            ids, motivo = [], bullet[1]
        motivo = re.sub(r'[*`"“”]', "", motivo).strip()
        if re.match(r"ok\s+todos(?=\s*[:.;(]|$)", motivo, re.I):
            ids = para_testar
        elif comando := re.match(rf"{acao}\s+(#?{ID}\b.*)", motivo, re.I):
            ids = _ids_iniciais(comando[1])
        elif not re.match(rf"(?:{acao}|ok dele|testei tudo tudo ok)\s*(?=[:.;(]|$)", motivo, re.I):
            continue
        registros.update((i, ln) for i in ids)
    return registros


def _ids_saber(texto):
    return {i for linha in texto.splitlines() if linha.startswith("- ") for i in _ids_iniciais(linha[2:])}


def confere(orq, mascara):
    """(linhas para mostrar, faltas)."""
    linhas, faltas = [], []
    t, falha = _le(orq, TESTAR, le_testar)
    antes = _ultima(orq, TESTAR)
    if falha:
        faltas.append(falha)
    if t:
        contado = (len(t["itens"]), len(t["espera"]), sum(x[2] for x in t["itens"].values()))
        for dito, real, nome in zip(t["cabecalho"], contado, ("para testar", "esperando data", "com erro"), strict=True):
            if dito != real:
                faltas.append(f".orq/{TESTAR} diz {dito} {nome}, contei {real}")
    p, falha = _le(orq, PENDENCIAS, le_pendencias)
    if falha:
        faltas.append(falha)
    if p and p["total"] != len(p["titulos"]):
        faltas.append(f".orq/{PENDENCIAS} diz {p['total']} para decidir agora, contei {len(p['titulos'])}")
    if not antes or (not t and (orq / TESTAR).exists()):
        return linhas, faltas
    a, falha = _le(antes.parent, antes.name, le_testar)
    if not a:
        linhas.append(f"sem comparação com a troca: a cópia {antes.name} não pôde ser lida")
        return linhas, faltas
    tinha = [*a["itens"], *a["espera"]]
    tem = [*t["itens"], *t["espera"]] if t else []
    linhas.append(f"para testar: {len(tinha)} antes, {len(tem)} agora (com os que esperam data)")
    hist_antes = _ultima(orq, HISTORICO)
    para_testar = a["itens"]
    try:
        velhos = _registros(hist_antes.read_text(encoding="utf-8"), para_testar) if hist_antes else set()
        hist = orq / HISTORICO
        novos = _registros(mascara(hist.read_text(encoding="utf-8")), para_testar) - velhos if hist.exists() else set()
    except (OSError, ValueError) as erro:
        faltas.append(f"não consegui ler .orq/{HISTORICO} ({type(erro).__name__})")
        novos = set()
    registrados = {i for i, _ in novos}
    saber = _ids_saber(t["saber"]) if t else set()
    faltas += [f"item {i} sumiu da .orq/{TESTAR} sem registro novo no .orq/{HISTORICO}"
               for i in tinha if i not in tem and i not in saber and i not in registrados]
    return linhas, faltas


def _listados(orq, t):
    """(PRs e issues, tarefas) que a lista cita, direto ou pelas linhas da FILA dos seus itens."""
    trechos = [t["saber"], *(f"{i} {x[0]}" for i, x in t["itens"].items())]
    md = (orq / TESTAR).read_text(encoding="utf-8")
    trechos += [_secao(md, "Para testar"), _secao(md, "Espera uma data", opcional=True)]
    texto = "\n".join(trechos)
    itens = {*t["itens"], *t["espera"], *_ids_saber(t["saber"])}
    numeros = {int(n) for n in re.findall(r"#(\d+)", texto)} | {int(i) for i in itens if i.isdigit() and i[0] != "0"}
    tarefas = {int(i) for i in itens if i.isdigit()} | {int(n) for n in re.findall(r"\b(?:com|e) a (0\d\d)\b", texto)}
    for nome in ("FILA.md", HISTORICO):
        try:
            linhas = (orq / nome).read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue  # sem a ligação tarefa→PR, o commit é apontado
        for ln in linhas:
            if not ln.startswith("|"):
                continue
            col = ln.strip("|").split("|")
            if nome == HISTORICO and len(col) >= 4:
                ids, situacao = _ids_iniciais(col[1]), col[3]
            elif nome == "FILA.md" and len(col) >= 2:
                ids, situacao = _ids_iniciais(col[0]), col[2] if len(col) >= 3 else col[1]
            else:
                continue
            if itens.isdisjoint(ids):
                continue
            # Só a PR da entrega no campo de situação, onde a FILA registra o merge ou a publicação.
            pr = re.match(r"\s*(?:PR #(\d+)\s+mesclada\b|no ar(?:[^(:;]*\(|:\s*)PR #(\d+)\b)",
                          situacao.strip(" *"), re.I)
            if pr:
                numeros.add(int(pr[1] or pr[2]))
    return numeros, tarefas


def publicacao(orq, antes, nova):
    """Aponta cada feat, fix ou perf publicado que a lista não cita. Devolve o erro, ou None se nada falta."""
    if not (orq / TESTAR).exists():
        print(f"projeto sem .orq/{TESTAR}: nada a conferir")
        return None
    t, falha = _le(orq, TESTAR, le_testar)
    if falha:
        return falha
    if antes.startswith("-") or nova.startswith("-"):
        return "git log: versão inválida"
    try:
        r = subprocess.run(["git", "-C", str(orq.parent), "log", "--format=%h %s", f"{antes}..{nova}", "--"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as erro:
        return f"git log falhou ({type(erro).__name__})"
    if r.returncode:
        return f"git log falhou: {r.stderr.strip().splitlines()[0] if r.stderr.strip() else r.returncode}"
    numeros, tarefas = _listados(orq, t)
    vistos, faltas = 0, []
    for ln in r.stdout.splitlines():
        assunto = ln.partition(" ")[2]
        if not re.match(r"(feat|fix|perf)(\([^)]*\))?!?:", assunto):
            continue
        vistos += 1
        refs = [int(n) for n in re.findall(r"#(\d+)", assunto)]
        # a última referência é a PR (squash); as anteriores são issues, que cobrem mais de uma entrega
        if (refs and refs[-1] in numeros) or tarefas & {int(n) for n in re.findall(r"\bt(\d{3})\b", assunto)}:
            continue
        issue = [f"#{n}" for n in refs[:-1] if n in numeros]
        faltas.append(f"{ln}  [conferir: só {', '.join(issue)} aparece na lista]" if issue else f"{ln}  [não está na lista]")
    print(f"{vistos} feat/fix/perf em {antes}..{nova}; {len(faltas)} sem item na .orq/{TESTAR}")
    for f in faltas:
        print(f)
    return "ponha na lista (para testar ou só para saber) o que faltar" if faltas else None
