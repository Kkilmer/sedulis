"""Núcleo do calendário de feriados e pontos facultativos da Paraíba.

Fontes:
  - Feriados nacionais: BrasilAPI (https://brasilapi.com.br/api/feriados/v1/<ano>)
  - Feriados e pontos facultativos estaduais: leis publicadas no Diário Oficial
  - Pontos facultativos: arquivo local editável (dados/pontos_facultativos.json)
    que é alimentado pelo monitor de notícias (fontes.py) + confirmação manual.

Só usa a biblioteca padrão do Python.
"""

from __future__ import annotations

import datetime as dt
import json
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
DADOS = BASE / "dados"
CACHE = DADOS / "cache"
PF_ARQUIVO = DADOS / "pontos_facultativos.json"
PF_BASE = DADOS / "pontos_facultativos.base.json"

for _pasta in (DADOS, CACHE):
    _pasta.mkdir(parents=True, exist_ok=True)

BRASILAPI = "https://brasilapi.com.br/api/feriados/v1/{ano}"
CABECALHOS = {
    "User-Agent": "CalendarioPB/1.0 (uso pessoal)",
    "Accept": "application/json",
}

DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
}

# Preenchido por coletar_eventos() quando alguma fonte falha (útil para o relatório).
ULTIMOS_ERROS: list[str] = []


def formatar_data_br(iso: str) -> str:
    """'2026-12-25' -> '25/12/2026'."""
    d = dt.date.fromisoformat(iso)
    return d.strftime("%d/%m/%Y")


def _baixar_json(url: str, timeout: int = 25):
    req = urllib.request.Request(url, headers=CABECALHOS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def feriados_nacionais(ano: int, atualizar: bool = False) -> list[dict]:
    """Feriados nacionais do ano. Usa cache local e só baixa se preciso."""
    cache = CACHE / f"nacionais_{ano}.json"
    if cache.exists() and not atualizar:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass

    try:
        bruto = _baixar_json(BRASILAPI.format(ano=ano))
    except Exception:
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))
        raise

    saida = [
        {
            "data": item["date"],
            "nome": item["name"],
            "tipo": "nacional",
            "fonte": "BrasilAPI",
        }
        for item in bruto
    ]
    cache.write_text(json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")
    return saida


def feriados_paraiba(ano: int) -> list[dict]:
    """Datas estaduais recorrentes baseadas na legislação da Paraíba.

    A Lei Estadual 3.489/1967 estabelece 5 de agosto como data magna. A Lei
    Estadual 14.278/2026 institui 29 de outubro como ponto facultativo anual.
    São João permanece como ponto facultativo estadual recorrente (Lei 9.811/2012).
    """
    return [
        {
            "data": f"{ano}-06-24",
            "nome": "São João (ponto facultativo estadual)",
            "tipo": "ponto_facultativo",
            "fonte": "Lei Estadual 9.811/2012",
        },
        {
            "data": f"{ano}-08-05",
            "nome": "Fundação da Paraíba / Nossa Senhora das Neves",
            "tipo": "estadual",
            "fonte": "Lei Estadual 3.489/1967",
        },
        {
            "data": f"{ano}-10-29",
            "nome": "Dia Estadual do Cuidado (ponto facultativo)",
            "tipo": "ponto_facultativo",
            "fonte": "Lei Estadual 14.278/2026 — Diário Oficial de 17/03/2026",
        },
    ]


# --------------------------------------------------------------------------
# Pontos facultativos (arquivo local editável)
# --------------------------------------------------------------------------

def carregar_pontos_facultativos() -> list[dict]:
    if not PF_ARQUIVO.exists():
        origem = PF_BASE if PF_BASE.exists() else None
        PF_ARQUIVO.write_text(
            origem.read_text(encoding="utf-8") if origem else "[]",
            encoding="utf-8",
        )
    try:
        dados = json.loads(PF_ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def salvar_pontos_facultativos(itens: list[dict]) -> None:
    itens = sorted(itens, key=lambda x: (x.get("data", ""), x.get("nome", "")))
    PF_ARQUIVO.write_text(
        json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def adicionar_ponto_facultativo(
    data: str,
    nome: str,
    fonte: str = "manual",
    confirmado: bool = True,
    link: str = "",
) -> dict:
    """Adiciona (ou atualiza) um ponto facultativo. `data` no formato AAAA-MM-DD."""
    dt.date.fromisoformat(data)  # valida
    itens = carregar_pontos_facultativos()
    novo = {
        "data": data,
        "nome": nome.strip(),
        "tipo": "ponto_facultativo",
        "fonte": fonte,
        "confirmado": confirmado,
        "link": link.strip(),
    }
    for i, it in enumerate(itens):
        if it.get("data") == data and it.get("nome") == novo["nome"]:
            itens[i] = {**it, **novo}
            salvar_pontos_facultativos(itens)
            return itens[i]
    itens.append(novo)
    salvar_pontos_facultativos(itens)
    return novo


def remover_ponto_facultativo(data: str, nome: str | None = None) -> int:
    itens = carregar_pontos_facultativos()
    antes = len(itens)
    itens = [
        it for it in itens
        if not (it.get("data") == data and (nome is None or it.get("nome") == nome))
    ]
    salvar_pontos_facultativos(itens)
    return antes - len(itens)


# --------------------------------------------------------------------------
# Montagem do calendário
# --------------------------------------------------------------------------

def coletar_eventos(
    ano: int, atualizar: bool = False, incluir_nao_confirmados: bool = False
) -> list[dict]:
    """Junta nacionais + estaduais + pontos facultativos (sem repetir)."""
    global ULTIMOS_ERROS
    ULTIMOS_ERROS = []
    eventos: list[dict] = []

    try:
        eventos.extend(feriados_nacionais(ano, atualizar=atualizar))
    except Exception as exc:  # rede fora / API caiu
        ULTIMOS_ERROS.append(f"feriados nacionais {ano}: {exc}")

    eventos.extend(feriados_paraiba(ano))

    for it in carregar_pontos_facultativos():
        data = it.get("data", "")
        if not data.startswith(f"{ano}-"):
            continue
        if not incluir_nao_confirmados and not it.get("confirmado", True):
            continue
        eventos.append(
            {
                "data": data,
                "nome": it.get("nome", "Ponto facultativo"),
                "tipo": it.get("tipo", "ponto_facultativo"),
                "fonte": it.get("fonte", "manual"),
                "link": it.get("link", ""),
            }
        )

    vistos: set[tuple[str, str]] = set()
    saida: list[dict] = []
    for ev in sorted(eventos, key=lambda x: (x["data"], x["nome"])):
        chave = (ev["data"], ev["nome"])
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append(ev)
    return saida


def eventos_de_hoje(eventos: list[dict], base: dt.date | None = None) -> list[dict]:
    base = base or dt.date.today()
    return [e for e in eventos if e["data"] == base.isoformat()]


def proximos_eventos(
    eventos: list[dict], dias: int = 60, base: dt.date | None = None
) -> list[dict]:
    base = base or dt.date.today()
    limite = base + dt.timedelta(days=dias)
    saida = []
    for ev in eventos:
        d = dt.date.fromisoformat(ev["data"])
        if base <= d <= limite:
            saida.append(
                {
                    **ev,
                    "dia_semana": DIAS_SEMANA[d.weekday()],
                    "data_br": d.strftime("%d/%m/%Y"),
                }
            )
    saida.sort(key=lambda x: (x["data"], x["nome"]))
    return saida


def eh_dia_util(
    data: dt.date, eventos: list[dict], contar_ponto_facultativo: bool = False
) -> bool:
    if data.weekday() >= 5:
        return False
    for ev in eventos:
        if ev["data"] != data.isoformat():
            continue
        if ev["tipo"] in ("nacional", "estadual"):
            return False
        if contar_ponto_facultativo and ev["tipo"] == "ponto_facultativo":
            return False
    return True


def proximos_dias_uteis(
    quantidade: int,
    eventos: list[dict],
    base: dt.date | None = None,
    contar_ponto_facultativo: bool = False,
) -> list[dt.date]:
    base = base or dt.date.today()
    saida: list[dt.date] = []
    dia = base
    while len(saida) < quantidade:
        if eh_dia_util(dia, eventos, contar_ponto_facultativo):
            saida.append(dia)
        dia += dt.timedelta(days=1)
    return saida
