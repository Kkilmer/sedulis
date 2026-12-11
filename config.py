"""Configura��o central do calend�rio/rotina (lida e gravada pela UI)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get("CONFIG_PATH", str(BASE / "config.json")))

DEFAULTS: dict[str, Any] = {
    "rotina": {
        "habilitada": True,
        "modo_agendamento": "manual",
        "hora_automacao": "06:00",
        "agendamento_automatico_ativo": False,
        "dias_semana": ["MON", "TUE", "WED"],
        "dias_bloqueados": [],
        # Comando a executar (relativo a esta pasta ou absoluto)
        "programa": "sedulis.bat",
        "log_dir": str(BASE / "dados" / "logs"),
        "prefixo_tarefa": "RotinaDiariaHoje",
        "pular_feriado": True,
        "pular_ponto_facultativo": True,
        "janelas": [
            {"nome": "0800", "hora": 8,  "minuto": 0,  "delta_min": -15, "delta_max": 10, "habilitada": True},
            {"nome": "1200", "hora": 12, "minuto": 0,  "delta_min": -15, "delta_max": 0, "habilitada": True},
            {"nome": "1330", "hora": 13, "minuto": 30, "delta_min": -15, "delta_max": 5, "habilitada": True},
            {"nome": "1630", "hora": 16, "minuto": 30, "delta_min": -10, "delta_max": 20, "habilitada": True},
        ],
    },
    "ponto": {
        "matricula": "",
        "url": "https://cge.pb.gov.br/gati/sap/Sap25.asp",
        "firefox": "",
        "perfil": str(BASE / "dados" / "perfil_firefox"),
        "porta_marionette": 2829,
        "log_dir": str(BASE / "dados" / "logs"),
        "dry_run": False,
    },
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def carregar() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        salvar(DEFAULTS)
        return json.loads(json.dumps(DEFAULTS))
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    # merge com defaults para garantir chaves novas
    merged = _deep_merge(DEFAULTS, data)
    return merged


def salvar(cfg: dict[str, Any]) -> dict[str, Any]:
    merged = _deep_merge(DEFAULTS, cfg)
    CONFIG_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def caminho_programa(cfg: dict[str, Any] | None = None) -> Path:
    cfg = cfg or carregar()
    prog = str(cfg["rotina"].get("programa", "sedulis.bat"))
    p = Path(prog)
    if not p.is_absolute():
        p = BASE / p
    return p
