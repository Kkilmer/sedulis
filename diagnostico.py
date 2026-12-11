"""Diagnóstico da página do SAP, sem abrir o Firefox.

Sem Firefox e PowerShell no host não é possível executar o `sedulis_ponto.ps1` completo
(PowerShell + Firefox Marionette + Agendador de Tarefas). Este módulo faz
uma verificação server-side da URL configurada: baixa o HTML, mede o tempo,
procura os seletores usados pela automação e reporta o que encontrou.

Serve como alternativa informativa ao teste quando o Firefox local não está disponível.
Só usa a biblioteca padrão.
"""

from __future__ import annotations

import re
import shutil
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CABECALHOS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Firefox/128.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

SELETORES = {
    "#edMatricula": r"id\s*=\s*[\"']edMatricula[\"']",
    'input[name="BtSalvar"]': r"name\s*=\s*[\"']BtSalvar[\"']",
    ".confirm-overlay": r"confirm-overlay",
    ".success-hero": r"success-hero",
    ".alert-error": r"alert-error",
    ".alert-warning": r"alert-warning",
}

RE_TITULO = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
RE_SENHA = re.compile(r"type\s*=\s*[\"']password[\"']|name\s*=\s*[\"'](?:senha|password|passwd)[\"']", re.I)


def _firefox() -> str | None:
    """Tenta localizar o Firefox no host atual (informativo)."""
    candidatos: list[Path] = []
    if sys.platform == "win32":
        import os

        for base in (
            os.environ.get("ProgramFiles"),
            os.environ.get("ProgramFiles(x86)"),
            os.environ.get("LOCALAPPDATA"),
        ):
            if base:
                candidatos.append(Path(base) / "Mozilla Firefox" / "firefox.exe")
    else:
        achado = shutil.which("firefox") or shutil.which("firefox-esr")
        if achado:
            return achado
    for caminho in candidatos:
        try:
            if caminho.is_file():
                return str(caminho)
        except OSError:
            continue
    return None


def _porta_aberta(porta: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(porta)), timeout=0.4):
            return True
    except OSError:
        return False


def _decodificar(bruto: bytes, content_type: str) -> str:
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        charset = m.group(1)
    for tentativa in (charset, "utf-8", "latin-1"):
        try:
            return bruto.decode(tentativa, errors="replace")
        except LookupError:
            continue
    return bruto.decode("latin-1", errors="replace")


def diagnosticar(url: str, porta_marionette: int = 2829) -> dict:
    """Baixa a página do SAP e confere os seletores da automação."""
    url = (url or "").strip()
    base = {
        "ok": False,
        "modo": "diagnostico",
        "url": url,
        "plataforma": sys.platform,
        "windows": sys.platform == "win32",
        "firefox": _firefox(),
        "porta_marionette": int(porta_marionette or 2829),
        "porta_aberta": False,
        "status": None,
        "bytes": 0,
        "segundos": 0.0,
        "titulo": "",
        "seletores": {},
        "login_detectado": False,
        "mensagem": "",
        "erro": "",
    }
    if not url:
        base["erro"] = "URL do SAP vazia na configuração."
        base["mensagem"] = "Informe a URL do SAP na página Ponto."
        return base

    if sys.platform == "win32":
        base["porta_aberta"] = _porta_aberta(base["porta_marionette"])

    inicio = time.time()
    try:
        req = urllib.request.Request(url, headers=CABECALHOS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            bruto = resp.read()
            content_type = resp.headers.get("Content-Type", "")
            base["status"] = getattr(resp, "status", None) or resp.getcode()
            base["url_final"] = resp.geturl()
    except urllib.error.HTTPError as exc:
        base["segundos"] = round(time.time() - inicio, 2)
        base["status"] = exc.code
        base["erro"] = f"HTTP {exc.code} ao abrir a página."
        base["mensagem"] = base["erro"]
        return base
    except Exception as exc:
        base["segundos"] = round(time.time() - inicio, 2)
        base["erro"] = f"{type(exc).__name__}: {exc}"
        base["mensagem"] = "Não foi possível acessar a URL a partir deste servidor."
        return base

    base["segundos"] = round(time.time() - inicio, 2)
    base["bytes"] = len(bruto)
    html = _decodificar(bruto, content_type)
    m = RE_TITULO.search(html)
    if m:
        base["titulo"] = re.sub(r"\s+", " ", m.group(1)).strip()[:180]
    base["seletores"] = {
        seletor: bool(re.search(padrao, html, re.I))
        for seletor, padrao in SELETORES.items()
    }
    base["login_detectado"] = bool(RE_SENHA.search(html))

    essenciais = (
        base["seletores"].get("#edMatricula", False)
        and base["seletores"].get('input[name="BtSalvar"]', False)
    )
    base["ok"] = bool(base["status"] == 200 and essenciais)
    if base["ok"]:
        base["mensagem"] = (
            "Página acessível e seletores essenciais encontrados "
            "(#edMatricula e input[name=\"BtSalvar\"])."
        )
    elif base["status"] == 200:
        faltando = [
            seletor
            for seletor in ("#edMatricula", 'input[name="BtSalvar"]')
            if not base["seletores"].get(seletor)
        ]
        base["mensagem"] = (
            "A página respondeu, mas estes seletores não apareceram: "
            + ", ".join(faltando)
            + ". Confira a URL ou o layout do SAP."
        )
    else:
        base["mensagem"] = f"A página respondeu com status {base['status']}."
    return base


if __name__ == "__main__":
    import json

    alvo = sys.argv[1] if len(sys.argv) > 1 else "https://cge.pb.gov.br/gati/sap/Sap25.asp"
    print(json.dumps(diagnosticar(alvo), ensure_ascii=False, indent=2))
