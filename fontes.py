"""Monitor de notícias sobre ponto facultativo na Paraíba.

Como decretos de ponto facultativo não saem em API pronta (e os portais
oficiais da PB bloqueiam acesso automático), a estratégia é ler o RSS de
notícias do Google e destacar as matérias que falam de "ponto facultativo"
na Paraíba. Cada matéria vira um *candidato* que você confirma (com data)
no painel. A partir da confirmação, a data entra no calendário.

Além do RSS geral, é consultada uma busca específica por decretos do
Governo da Paraíba. As datas citadas no título são extraídas de forma
best-effort (inclusive "7 e 8 de dezembro", "próxima segunda" e "véspera
do feriado de Nossa Senhora da Conceição").

Só usa a biblioteca padrão do Python.
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import hashlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import feriados
from feriados import DADOS, MESES

NOTICIAS_ARQUIVO = DADOS / "noticias_pf.json"
CONSULTAS_ARQUIVO = DADOS / "consulta_pf.json"

GOOGLE_NEWS = (
    "https://news.google.com/rss/search?q=%22ponto+facultativo%22+Para%C3%ADba"
    "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
)
# Segunda fonte: decretos/comunicados do Governo do Estado.
GOOGLE_NEWS_ESTADUAL = (
    "https://news.google.com/rss/search?q=%22ponto+facultativo%22+%22Governo+da+Para%C3%ADba%22"
    "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
)
# Busca limitada a canais oficiais do Estado e ao Diário Oficial A União.
GOOGLE_NEWS_OFICIAL = (
    "https://news.google.com/rss/search?q=%22ponto+facultativo%22+"
    "(site%3Aparaiba.pb.gov.br+OR+site%3Aauniao.pb.gov.br+OR+site%3Adonavera.pb.gov.br)"
    "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
)
CABECALHOS = {"User-Agent": "CalendarioPB/1.0 (uso pessoal)"}
ULTIMOS_ERROS_BUSCA: list[str] = []

DIAS_SEMANA_PT = {
    "segunda": 0, "segunda-feira": 0,
    "terça": 1, "terca": 1, "terça-feira": 1, "terca-feira": 1,
    "quarta": 2, "quarta-feira": 2,
    "quinta": 3, "quinta-feira": 3,
    "sexta": 4, "sexta-feira": 4,
    "sábado": 5, "sabado": 5,
    "domingo": 6,
}

# Feriados usados como âncora para resolver "véspera do feriado de ...".
FERIADOS_ANCORA = {
    "nossa senhora da conceição": (12, 8),
    "nossa senhora da conceicao": (12, 8),
    "conceição": (12, 8),
    "conceicao": (12, 8),
    "finados": (11, 2),
    "dia do servidor público": (10, 28),
    "dia do servidor publico": (10, 28),
    "servidor público": (10, 28),
    "servidor publico": (10, 28),
    "natal": (12, 25),
    "são joão": (6, 24),
    "sao joao": (6, 24),
}

RE_PF = re.compile(r"ponto\s+facultativo|expediente\s+facultativo|facultativ", re.I)
RE_DATA_BR = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
RE_LISTA_MES = re.compile(
    r"\b(\d{1,2}(?:\s*(?:,|e|a)\s*\d{1,2})+)\s+de\s+([A-Za-zÀ-ÿ]+)", re.I
)
RE_DIA_MES = re.compile(r"\b(\d{1,2})\s+de\s+([A-Za-zÀ-ÿ]+)", re.I)
RE_LISTA_DIAS = re.compile(
    r"\bdias?\s+(\d{1,2}(?:\s*(?:,|e|a)\s*\d{1,2})+)", re.I
)
RE_PARENTESE = re.compile(r"\((\d{1,2})\)")
RE_RELATIVO = re.compile(
    r"\b(pr[óo]xim[ao]|nest[ae])\s+((?:segunda|terça|terca|quarta|quinta|sexta|"
    r"sábado|sabado|domingo)(?:-feira)?)\b",
    re.I,
)
RE_ESCOPO_ESTADUAL = re.compile(
    r"governo da para[íi]ba|governador|estado decreta|servidores p[úu]blicos|"
    r"servidores do estado|reparti[çc][õo]es p[úu]blicas|para[íi]ba ter[áa] ponto facultativo",
    re.I,
)
RE_ESCOPO_MUNICIPAL = re.compile(
    r"prefeitura|municipal|campina grande|jo[ãa]o pessoa|capital|padroeira da cidade",
    re.I,
)
RE_ESCOPO_FEDERAL = re.compile(
    r"justi[çc]a eleitoral|tribunal|federal|trt|tre-", re.I
)


def _baixar(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers=CABECALHOS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_pubdate(texto: str) -> str | None:
    """'Thu, 03 Dec 2026 00:03:58 GMT' -> '2026-12-03'."""
    if not texto:
        return None
    try:
        return parsedate_to_datetime(texto).date().isoformat()
    except Exception:
        return None


def _id_noticia(titulo: str, link: str) -> str:
    base = (link or titulo).strip().encode("utf-8")
    return hashlib.sha1(base).hexdigest()[:16]


def _normalizar_mes(nome: str) -> str:
    return (nome or "").strip().lower()


def _data_iso(ano: int, mes: int, dia: int) -> str | None:
    try:
        return dt.date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def _ano_para_mes(ano_pub: int, mes_pub: int, mes_alvo: int) -> int:
    """Ajusta o ano quando a notícia fala de um mês na virada do ano."""
    if mes_alvo < mes_pub - 6:
        return ano_pub + 1
    if mes_alvo > mes_pub + 6:
        return ano_pub - 1
    return ano_pub


def _dias_da_lista(texto: str) -> list[int]:
    dias: list[int] = []
    for bruto in re.findall(r"\d{1,2}", texto or ""):
        try:
            dias.append(int(bruto))
        except ValueError:
            continue
    return dias


def _datas_relativas(titulo: str, pub: dt.date) -> set[str]:
    """Resolve 'próxima segunda' e 'nesta sexta-feira' a partir da publicação."""
    saida: set[str] = set()
    for m in RE_RELATIVO.finditer(titulo):
        chave = m.group(2).strip().lower()
        alvo = DIAS_SEMANA_PT.get(chave)
        if alvo is None:
            continue
        delta = (alvo - pub.weekday()) % 7
        if m.group(1).lower().startswith("pr") and delta == 0:
            # "próxima segunda" publicada numa segunda = a da semana seguinte
            delta = 7
        data = _data_iso(pub.year, pub.month, pub.day)
        if data:
            d = dt.date.fromisoformat(data) + dt.timedelta(days=delta)
            saida.add(d.isoformat())
    return saida


def _datas_ancora(titulo: str, pub: dt.date) -> set[str]:
    """Resolve 'véspera do feriado de X' usando feriados conhecidos."""
    baixo = titulo.lower()
    saida: set[str] = set()
    if "véspera" not in baixo and "vespera" not in baixo and "antes do feriado" not in baixo:
        return saida
    for nome, (mes, dia) in FERIADOS_ANCORA.items():
        if nome not in baixo:
            continue
        ano = _ano_para_mes(pub.year, pub.month, mes)
        # Na virada do ano, o ano corrente pode já ser o seguinte.
        if abs((dt.date(ano, mes, dia) - pub).days) > 120:
            ano = pub.year
        feriado = _data_iso(ano, mes, dia)
        if not feriado:
            continue
        d = dt.date.fromisoformat(feriado)
        antes = d - dt.timedelta(days=1)
        saida.add(antes.isoformat())
        if "antes do feriado" not in baixo:
            saida.add(feriado)
        break
    return saida


def sugerir_datas(titulo: str, publicado: str | None) -> list[str]:
    """Extrai do título todas as datas prováveis do ponto facultativo.

    É uma heurística (best-effort). A confirmação final continua no painel,
    mas os formatos mais comuns já são reconhecidos:

      'ponto facultativo na segunda-feira (7)'
      'ponto facultativo em 7 e 8 de dezembro'
      'ponto facultativo nos dias 07/12 e 08/12'
      'ponto facultativo na próxima segunda'
      'véspera do feriado de Nossa Senhora da Conceição'
    """
    if not titulo:
        return []
    try:
        pub = dt.date.fromisoformat(publicado) if publicado else dt.date.today()
    except ValueError:
        pub = dt.date.today()

    encontrados: set[str] = set()

    # dd/mm ou dd/mm/aaaa
    for m in RE_DATA_BR.finditer(titulo):
        dia, mes = int(m.group(1)), int(m.group(2))
        ano = int(m.group(3)) if m.group(3) else _ano_para_mes(pub.year, pub.month, mes)
        if ano < 100:
            ano += 2000
        data = _data_iso(ano, mes, dia)
        if data:
            encontrados.add(data)

    # "7 e 8 de dezembro" / "7, 8 e 9 de dezembro" / "7 a 9 de dezembro"
    for m in RE_LISTA_MES.finditer(titulo):
        mes = MESES.get(_normalizar_mes(m.group(2)))
        if not mes:
            continue
        ano = _ano_para_mes(pub.year, pub.month, mes)
        for dia in _dias_da_lista(m.group(1)):
            data = _data_iso(ano, mes, dia)
            if data:
                encontrados.add(data)

    # "8 de dezembro" (data única)
    for m in RE_DIA_MES.finditer(titulo):
        mes = MESES.get(_normalizar_mes(m.group(2)))
        if not mes:
            continue
        ano = _ano_para_mes(pub.year, pub.month, mes)
        data = _data_iso(ano, mes, int(m.group(1)))
        if data:
            encontrados.add(data)

    # "nos dias 7 e 8 deste mês" (sem mês explícito)
    for m in RE_LISTA_DIAS.finditer(titulo):
        for dia in _dias_da_lista(m.group(1)):
            data = _data_iso(pub.year, pub.month, dia)
            if data:
                encontrados.add(data)

    # "(7)" / "(07)" -> usa o mês da publicação
    for m in RE_PARENTESE.finditer(titulo):
        data = _data_iso(pub.year, pub.month, int(m.group(1)))
        if data:
            encontrados.add(data)

    # "próxima segunda", "nesta sexta-feira"
    encontrados.update(_datas_relativas(titulo, pub))

    # "véspera do feriado de Nossa Senhora da Conceição"
    encontrados.update(_datas_ancora(titulo, pub))

    # Descarta ruído muito distante da data da matéria.
    limite_ini = pub - dt.timedelta(days=60)
    limite_fim = pub + dt.timedelta(days=150)
    validos: list[str] = []
    for iso in encontrados:
        try:
            d = dt.date.fromisoformat(iso)
        except ValueError:
            continue
        if limite_ini <= d <= limite_fim:
            validos.append(iso)
    return sorted(set(validos))


def sugerir_data(titulo: str, publicado: str | None) -> str | None:
    """Primeira data sugerida (compatibilidade com o formato antigo)."""
    datas = sugerir_datas(titulo, publicado)
    return datas[0] if datas else None


def escopo_noticia(titulo: str) -> str:
    """Classifica a abrangência provável da notícia."""
    if RE_ESCOPO_ESTADUAL.search(titulo):
        return "estadual"
    if RE_ESCOPO_MUNICIPAL.search(titulo):
        return "municipal"
    if RE_ESCOPO_FEDERAL.search(titulo):
        return "federal"
    return "indefinido"


def _itens_do_rss(bruto: bytes) -> list[dict]:
    raiz = ET.fromstring(bruto)
    itens: list[dict] = []
    for item in raiz.iter("item"):
        titulo = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        publicado = _parse_pubdate(item.findtext("pubDate") or "")
        fonte_el = item.find("source")
        fonte = (fonte_el.text or "").strip() if fonte_el is not None else ""
        fonte_url = fonte_el.get("url", "").strip() if fonte_el is not None else ""
        if not titulo:
            continue
        itens.append(
            {
                "id": _id_noticia(titulo, link),
                "titulo": titulo,
                "link": link,
                "publicado": publicado,
                "fonte": fonte,
                "fonte_url": fonte_url,
                "sugestao_data": sugerir_data(titulo, publicado),
            }
        )
    return itens


def buscar_noticias(limite: int = 40) -> list[dict]:
    """Consulta notícias gerais, estaduais e canais oficiais da Paraíba."""
    global ULTIMOS_ERROS_BUSCA
    itens: list[dict] = []
    erros: list[str] = []
    urls = (
        ("Notícias da Paraíba", GOOGLE_NEWS),
        ("Notícias estaduais", GOOGLE_NEWS_ESTADUAL),
        ("Governo da Paraíba / Diário Oficial", GOOGLE_NEWS_OFICIAL),
    )
    with ThreadPoolExecutor(max_workers=len(urls)) as executor:
        tarefas = {executor.submit(_baixar, url): nome for nome, url in urls}
        for tarefa, nome in tarefas.items():
            try:
                itens.extend(_itens_do_rss(tarefa.result()))
            except Exception as exc:
                erros.append(f"{nome}: {exc}")
    ULTIMOS_ERROS_BUSCA = erros
    if not itens:
        raise RuntimeError("; ".join(erros) or "nenhum RSS retornou notícias")

    vistos: set[str] = set()
    unicos: list[dict] = []
    for item in sorted(itens, key=lambda x: x.get("publicado") or "", reverse=True):
        chave = item.get("link") or item["titulo"]
        if chave in vistos:
            continue
        vistos.add(chave)
        unicos.append(item)
    return unicos[:limite]


def carregar_noticias() -> list[dict]:
    import json

    if not NOTICIAS_ARQUIVO.exists():
        return []
    try:
        dados = json.loads(NOTICIAS_ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def salvar_noticias(itens: list[dict]) -> None:
    import json

    itens = sorted(itens, key=lambda x: x.get("publicado") or "", reverse=True)
    NOTICIAS_ARQUIVO.write_text(
        json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def atualizar_noticias(limite: int = 60) -> tuple[int, list[dict]]:
    """Mescla as notícias baixadas com as já guardadas.

    Preserva o status de cada matéria (novo/confirmado/descartado) e, ao
    final, importa automaticamente sugestões *estaduais* de alta confiança.
    Retorna (quantidade_de_novas, lista_completa).
    """
    antigas = {n["id"]: n for n in carregar_noticias() if n.get("id")}
    novas = 0
    hoje = dt.date.today().isoformat()
    for n in buscar_noticias(limite=limite):
        if n["id"] in antigas:
            # atualiza campos que podem mudar, preservando o status
            antigas[n["id"]].update(
                {
                    "titulo": n["titulo"],
                    "link": n["link"],
                    "publicado": n["publicado"],
                    "fonte": n["fonte"],
                    "fonte_url": n.get("fonte_url", antigas[n["id"]].get("fonte_url", "")),
                    "sugestao_data": n["sugestao_data"],
                }
            )
        else:
            n["status"] = "novo"
            n["visto_em"] = hoje
            antigas[n["id"]] = n
            novas += 1
    lista = list(antigas.values())
    salvar_noticias(lista)
    try:
        importar_sugestoes_estaduais()
    except Exception:
        # A importação é um bônus; nunca impede a atualização das notícias.
        pass
    return novas, lista


def ultima_consulta_manual() -> dict | None:
    """Retorna o resultado persistido da consulta manual mais recente."""
    import json

    if not CONSULTAS_ARQUIVO.exists():
        return None
    try:
        dados = json.loads(CONSULTAS_ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else None
    except Exception:
        return None


def _salvar_consulta_manual(resultado: dict) -> None:
    import json

    DADOS.mkdir(parents=True, exist_ok=True)
    CONSULTAS_ARQUIVO.write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def consultar_web_pf() -> dict:
    """Consulta notícias e canais oficiais e registra o resultado para o painel."""
    consultado_em = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        novas, noticias = atualizar_noticias()
    except Exception as exc:
        resultado = {
            "ok": False,
            "consultado_em": consultado_em,
            "erro": str(exc),
            "resultados": [],
            "pontos_confirmados": [],
        }
        _salvar_consulta_manual(resultado)
        return resultado

    relevantes = []
    for noticia in noticias:
        titulo = noticia.get("titulo") or ""
        if not RE_PF.search(titulo):
            continue
        relevantes.append({
            "titulo": titulo,
            "fonte": noticia.get("fonte") or "Notícia",
            "fonte_url": noticia.get("fonte_url") or "",
            "link": noticia.get("link") or "",
            "publicado": noticia.get("publicado"),
            "datas": sugerir_datas(titulo, noticia.get("publicado")),
            "status": noticia.get("status") or "novo",
        })
    relevantes.sort(
        key=lambda item: (
            _fonte_oficial(item.get("fonte_url") or ""),
            item.get("publicado") or "",
        ),
        reverse=True,
    )

    hoje = dt.date.today()
    confirmados = [
        item for item in feriados.carregar_pontos_facultativos()
        if item.get("confirmado", True)
        and item.get("tipo", "ponto_facultativo") == "ponto_facultativo"
        and item.get("data", "") >= hoje.isoformat()
    ]
    confirmados.sort(key=lambda item: item.get("data", ""))
    resultado = {
        "ok": True,
        "consultado_em": consultado_em,
        "noticias_novas": novas,
        "total_relevantes": len(relevantes),
        "resultados": relevantes[:20],
        "pontos_confirmados": confirmados,
        "avisos": list(ULTIMOS_ERROS_BUSCA),
    }
    _salvar_consulta_manual(resultado)
    return resultado


def marcar_status(noticia_id: str, status: str) -> None:
    """status: 'novo' | 'confirmado' | 'descartado'."""
    lista = carregar_noticias()
    for n in lista:
        if n.get("id") == noticia_id:
            n["status"] = status
    salvar_noticias(lista)


# --------------------------------------------------------------------------
# Sugestões de ponto facultativo a partir das notícias
# --------------------------------------------------------------------------

_PRIORIDADE_ESCOPO = {"estadual": 0, "federal": 1, "municipal": 2, "indefinido": 3}


def _fonte_oficial(fonte_url: str) -> bool:
    dominio = (urlparse((fonte_url or "").strip()).hostname or "").lower()
    return (
        dominio == "paraiba.pb.gov.br"
        or dominio.endswith(".paraiba.pb.gov.br")
        or dominio == "auniao.pb.gov.br"
        or dominio.endswith(".auniao.pb.gov.br")
        or dominio == "donavera.pb.gov.br"
        or dominio.endswith(".donavera.pb.gov.br")
    )


def _nome_sugestao(titulo: str, escopo: str) -> str:
    prefixo = "Ponto facultativo estadual" if escopo == "estadual" else "Ponto facultativo"
    limpo = re.sub(r"\s+", " ", titulo or "").strip()
    if len(limpo) > 95:
        limpo = limpo[:92].rstrip() + "…"
    return f"{prefixo} — {limpo}" if limpo else prefixo


def sugestoes_pf(incluir_confirmadas: bool = False) -> list[dict]:
    """Lista datas candidatas extraídas das notícias guardadas.

    Cada item representa uma data. Quando a mesma data aparece em várias
    matérias, mantém a de maior abrangência (estadual > federal > municipal).
    """
    confirmadas = {
        it.get("data")
        for it in feriados.carregar_pontos_facultativos()
        if it.get("data")
    }
    hoje = dt.date.today()
    escolhidas: dict[str, dict] = {}

    for noticia in carregar_noticias():
        titulo = noticia.get("titulo") or ""
        if not RE_PF.search(titulo):
            continue
        escopo = escopo_noticia(titulo)
        for iso in sugerir_datas(titulo, noticia.get("publicado")):
            if not incluir_confirmadas and iso in confirmadas:
                continue
            try:
                d = dt.date.fromisoformat(iso)
            except ValueError:
                continue
            # Evita sugestões históricas irrelevantes.
            if d < hoje - dt.timedelta(days=60):
                continue
            item = {
                "id": f"{noticia.get('id', '')}:{iso}",
                "noticia_id": noticia.get("id", ""),
                "data": iso,
                "data_br": d.strftime("%d/%m/%Y"),
                "dia_semana": feriados.DIAS_SEMANA[d.weekday()],
                "nome": _nome_sugestao(titulo, escopo),
                "fonte": noticia.get("fonte") or "Notícia",
                "fonte_url": noticia.get("fonte_url") or "",
                "fonte_oficial": _fonte_oficial(noticia.get("fonte_url") or ""),
                "link": noticia.get("link") or "",
                "publicado": noticia.get("publicado"),
                "titulo": titulo,
                "escopo": escopo,
                "confianca": "alta",
            }
            atual = escolhidas.get(iso)
            prioridade = (_PRIORIDADE_ESCOPO[escopo], not item["fonte_oficial"])
            prioridade_atual = (
                (_PRIORIDADE_ESCOPO[atual["escopo"]], not atual.get("fonte_oficial", False))
                if atual else None
            )
            if atual is None or prioridade < prioridade_atual:
                escolhidas[iso] = item

    return sorted(
        escolhidas.values(),
        key=lambda x: (x["data"], _PRIORIDADE_ESCOPO[x["escopo"]], x["fonte"]),
    )


def importar_sugestoes_estaduais() -> list[dict]:
    """Importa sugestões futuras publicadas em canais oficiais do Estado.

    Notícias de outros veículos continuam como sugestões para conferência; só
    domínio oficial do Governo da Paraíba ou do Diário Oficial entra sozinho.
    """
    hoje = dt.date.today()
    adicionados: list[dict] = []
    for sug in sugestoes_pf():
        if sug.get("escopo") != "estadual":
            continue
        fonte_url = (sug.get("fonte_url") or "").strip()
        if not _fonte_oficial(fonte_url):
            continue
        try:
            d = dt.date.fromisoformat(sug["data"])
        except (KeyError, ValueError):
            continue
        if d < hoje - dt.timedelta(days=1):
            continue
        try:
            item = feriados.adicionar_ponto_facultativo(
                sug["data"],
                sug["nome"],
                fonte="Fonte oficial — " + (sug.get("fonte") or "Governo da Paraíba"),
                link=sug.get("link", ""),
            )
        except Exception:
            continue
        adicionados.append(item)
    return adicionados
