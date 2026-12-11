"""Histórico de execuções do Konnix Sedulis, lido dos logs locais.

Fontes:
  - `ponto_AAAAMMDD.log`      -> registros de ponto feitos por sedulis_ponto.ps1
  - `agendador_AAAAMMDD.log`  -> execuções da rotina (agendar_hoje)
  - `verificacao_AAAAMMDD.log` -> buscas semanais de ponto facultativo

Os logs podem estar na pasta configurada em `config.json` (`log_dir`), em
`dados/logs` ou no diretório local apontado por `SEDULIS_LOG_DIR`.

Somente biblioteca padrão.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path

import config
import feriados

LIMITE_PONTO = 80
LIMITE_ROTINA = 60
LIMITE_VERIFICACOES = 30

RE_INICIADO = re.compile(r"Iniciado em:\s*(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}:\d{2})")
RE_DATA_HORA = re.compile(r"(?:Data/hora|Registrado):.*?(\d{2}/\d{2}/\d{4}).*?(\d{2}:\d{2})")
RE_RESULTADO = re.compile(r"Resultado:\s*(SUCESSO|FALHA)")
RE_HORARIO_TAREFA = re.compile(r"\[OK\]\s+\S+\s+horario=(\d{2}:\d{2})")
RE_VERIF_INICIO = re.compile(r"\[(\d{2}:\d{2}:\d{2})\]\s+Iniciando")
RE_VERIF_NUMEROS = re.compile(
    r"Eventos nos próximos \d+d:\s*(\d+)\s*\|\s*pontos facultativos:\s*(\d+)\s*\|\s*notícias novas:\s*(\d+)"
)


def _parse_data_hora(data_br: str, hora: str) -> dt.datetime | None:
    formato = "%d/%m/%Y %H:%M:%S" if hora.count(":") == 2 else "%d/%m/%Y %H:%M"
    try:
        return dt.datetime.strptime(f"{data_br} {hora}", formato)
    except ValueError:
        return None


def _entrada(quando: dt.datetime, **extra) -> dict:
    return {
        "quando": quando.strftime("%Y-%m-%dT%H:%M:%S"),
        "data_br": quando.strftime("%d/%m/%Y"),
        "hora": quando.strftime("%H:%M"),
        "dia_semana": feriados.DIAS_SEMANA[quando.weekday()],
        **extra,
    }


def _diretorios_log() -> list[Path]:
    candidatos: list[Path] = []

    env = os.environ.get("SEDULIS_LOG_DIR", "")
    for parte in env.split(os.pathsep):
        if parte.strip():
            candidatos.append(Path(parte.strip()))

    try:
        cfg = config.carregar()
        for chave in ("rotina", "ponto"):
            valor = cfg.get(chave, {}).get("log_dir")
            if valor:
                candidatos.append(Path(str(valor)))
    except Exception:
        pass

    candidatos.append(feriados.DADOS / "logs")

    vistos: set[str] = set()
    saida: list[Path] = []
    for pasta in candidatos:
        try:
            if not pasta.is_dir():
                continue
            chave = str(pasta.resolve()).lower()
        except OSError:
            continue
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append(pasta)
    return saida


def _arquivos(padrao: str, limite: int) -> list[Path]:
    encontrados: list[Path] = []
    for pasta in _diretorios_log():
        try:
            encontrados.extend(pasta.glob(padrao))
        except OSError:
            continue
    encontrados = [p for p in encontrados if p.is_file()]
    encontrados.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return encontrados[:limite]


def _linhas(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _limpar(texto: str, limite: int = 180) -> str:
    t = re.sub(r"\s+", " ", texto or "").strip()
    return t[:limite]


# ---------------------------------------------------------------- ponto -----

def _ler_ponto_arquivo(path: Path) -> list[dict]:
    blocos: list[dict] = []
    atual: dict | None = None
    for linha in _linhas(path):
        m = RE_INICIADO.search(linha)
        if m:
            atual = {
                "inicio": _parse_data_hora(m.group(1), m.group(2)),
                "registro": None,
                "resultado": None,
                "dry_run": False,
                "detalhe": "",
                "motivo": "",
            }
            blocos.append(atual)
            continue
        if atual is None:
            continue

        if "DryRun" in linha or "DRY RUN" in linha.upper():
            atual["dry_run"] = True

        m = RE_DATA_HORA.search(linha)
        if m and atual["registro"] is None:
            atual["registro"] = _parse_data_hora(m.group(1), m.group(2))

        m = RE_RESULTADO.search(linha)
        if m:
            atual["resultado"] = m.group(1).lower()

        if "Confirmacao:" in linha:
            atual["detalhe"] = _limpar(linha.split("Confirmacao:", 1)[1], 140)
        elif "FALHA:" in linha and not atual["motivo"]:
            atual["motivo"] = _limpar(linha.split("FALHA:", 1)[1], 160)
        elif "Motivo:" in linha and not atual["motivo"]:
            atual["motivo"] = _limpar(linha.split("Motivo:", 1)[1], 160)

    saida: list[dict] = []
    for bloco in blocos:
        if bloco["dry_run"]:
            resultado = "dryrun"
        elif bloco["resultado"]:
            resultado = bloco["resultado"]
        else:
            # execução ainda em andamento ou log truncado
            continue

        quando = bloco["registro"] or bloco["inicio"]
        if not quando:
            continue

        detalhe = bloco["detalhe"] or bloco["motivo"]
        if resultado == "dryrun":
            detalhe = detalhe or "Teste sem registrar ponto"
        elif resultado == "falha":
            detalhe = detalhe or "Registro não confirmado"

        saida.append(_entrada(quando, resultado=resultado, detalhe=detalhe))

    return saida


def _historico_ponto() -> list[dict]:
    registros: list[dict] = []
    for arquivo in _arquivos("ponto_*.log", 180):
        registros.extend(_ler_ponto_arquivo(arquivo))
    return _ordenar(registros)[:LIMITE_PONTO]


# --------------------------------------------------------------- rotina -----

def _ler_agendador_arquivo(path: Path) -> list[dict]:
    blocos: list[dict] = []
    atual: dict | None = None
    for linha in _linhas(path):
        m = RE_INICIADO.search(linha)
        if m:
            atual = {"inicio": _parse_data_hora(m.group(1), m.group(2)), "linhas": []}
            blocos.append(atual)
            continue
        if atual is not None and linha.strip():
            atual["linhas"].append(linha.strip())

    saida: list[dict] = []
    for bloco in blocos:
        if not bloco["inicio"]:
            continue
        texto = "\n".join(bloco["linhas"])
        baixo = texto.lower()
        criadas = texto.count("[OK]") if "[OK]" in texto else 0

        if "[erro]" in baixo:
            status = "erro"
        elif "desabilitada" in baixo:
            status = "desabilitado"
        elif criadas:
            status = "agendado"
        elif "pulado" in baixo or "encerrando" in baixo or "ja passou" in baixo:
            status = "pulado"
        else:
            status = "concluido"

        horarios = RE_HORARIO_TAREFA.findall(texto)
        detalhe = ("Horários gerados: " + ", ".join(horarios)) if horarios else ""
        for linha in bloco["linhas"]:
            if linha.startswith(("[AVISO]", "[ERRO]", "[OK]", "[CALENDARIO]", "[REPOSICAO]", "[WEB]")):
                if linha.startswith(("[ERRO]", "[AVISO]")):
                    detalhe = _limpar(linha, 170) + ((" · " + ", ".join(horarios)) if horarios else "")
                    break
                if not horarios and not detalhe:
                    detalhe = _limpar(linha, 170)
        if status == "agendado" and not detalhe:
            detalhe = f"{criadas} tarefa(s) criada(s)"

        saida.append(_entrada(bloco["inicio"], status=status, detalhe=detalhe))
    return saida


def _historico_rotina() -> list[dict]:
    registros: list[dict] = []
    for arquivo in _arquivos("agendador_*.log", 180):
        registros.extend(_ler_agendador_arquivo(arquivo))
    return _ordenar(registros)[:LIMITE_ROTINA]


# ---------------------------------------------------------- verificações ----

def _ler_verificacao_arquivo(path: Path) -> list[dict]:
    m = re.search(r"(\d{8})", path.stem)
    if not m:
        return []
    try:
        dia = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return []

    executacoes: list[dict] = []
    atual: dict | None = None
    for linha in _linhas(path):
        m = RE_VERIF_INICIO.search(linha)
        if m:
            try:
                hora = dt.datetime.strptime(m.group(1), "%H:%M:%S").time()
            except ValueError:
                continue
            atual = {
                "quando": dt.datetime.combine(dia, hora),
                "eventos": None,
                "pontos_facultativos": None,
                "noticias_novas": None,
                "ok": False,
                "erro": "",
            }
            executacoes.append(atual)
            continue
        if atual is None:
            continue

        m = RE_VERIF_NUMEROS.search(linha)
        if m:
            atual["eventos"] = int(m.group(1))
            atual["pontos_facultativos"] = int(m.group(2))
            atual["noticias_novas"] = int(m.group(3))

        if "Verificação concluída" in linha:
            atual["ok"] = True
        if "ERRO" in linha and not atual["erro"]:
            atual["erro"] = _limpar(linha, 170)

    saida: list[dict] = []
    for execucao in executacoes:
        pfs = execucao["pontos_facultativos"]
        saida.append(
            _entrada(
                execucao["quando"],
                eventos=execucao["eventos"],
                pontos_facultativos=pfs,
                noticias_novas=execucao["noticias_novas"],
                encontrou=bool(pfs and pfs > 0),
                ok=execucao["ok"],
                erro=execucao["erro"],
            )
        )
    return saida


def _historico_verificacoes() -> list[dict]:
    registros: list[dict] = []
    for arquivo in _arquivos("verificacao_*.log", 120):
        registros.extend(_ler_verificacao_arquivo(arquivo))
    return _ordenar(registros)[:LIMITE_VERIFICACOES]


# --------------------------------------------------------------- resumo -----

def _ordenar(registros: list[dict]) -> list[dict]:
    vistos: set[tuple] = set()
    unicos: list[dict] = []
    for item in sorted(registros, key=lambda r: r.get("quando", ""), reverse=True):
        chave = (
            item.get("quando"),
            item.get("resultado") or item.get("status") or item.get("erro") or item.get("ok"),
            item.get("detalhe") or "",
        )
        if chave in vistos:
            continue
        vistos.add(chave)
        unicos.append(item)
    return unicos


def resumo() -> dict:
    """Retorna os históricos prontos para a UI."""
    return {
        "ponto": _historico_ponto(),
        "rotina": _historico_rotina(),
        "verificacoes": _historico_verificacoes(),
        "diretorios": [str(p) for p in _diretorios_log()],
        "gerado_em": dt.datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(resumo(), ensure_ascii=False, indent=2))
