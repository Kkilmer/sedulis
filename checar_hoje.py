"""Verifica se hoje deve ter agendamento da rotina.

Sai com c�digo:
  0  = pode agendar (dia �til, sem feriado/ponto facultativo)
  10 = n�o agendar (fim de semana, feriado ou ponto facultativo)
  2  = erro na verifica��o (o chamador decide o que fazer)

Uso:
    py checar_hoje.py
    py checar_hoje.py --contar-ponto-facultativo   (padr�o)
    py checar_hoje.py --ignorar-ponto-facultativo
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys

import feriados


def main() -> int:
    parser = argparse.ArgumentParser(description="Checa se hoje � dia de agendar a rotina.")
    g = parser.add_mutually_exclusive_group()
    g.add_argument(
        "--contar-ponto-facultativo",
        action="store_true",
        default=True,
        help="Trata ponto facultativo como dia sem agendamento (padr�o).",
    )
    g.add_argument(
        "--ignorar-ponto-facultativo",
        action="store_true",
        help="Ignora pontos facultativos (agenda mesmo assim).",
    )
    args = parser.parse_args()

    contar_pf = not args.ignorar_ponto_facultativo
    hoje = dt.date.today()

    try:
        eventos = feriados.coletar_eventos(hoje.year, atualizar=False)
        # Se estivermos no fim do ano, garante o ano seguinte no cache (sem for�ar rede)
        if hoje.month == 12:
            try:
                eventos.extend(feriados.coletar_eventos(hoje.year + 1, atualizar=False))
            except Exception:
                pass
    except Exception as exc:
        print(f"ERRO|{hoje.isoformat()}|Falha ao consultar calendario: {exc}")
        return 2

    # Normaliza (remove duplicatas caso tenha juntado dois anos)
    vistos: set[tuple[str, str]] = set()
    unicos = []
    for ev in sorted(eventos, key=lambda x: (x["data"], x["nome"])):
        chave = (ev["data"], ev["nome"])
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(ev)

    dia_semana = feriados.DIAS_SEMANA[hoje.weekday()]
    data_br = hoje.strftime("%d/%m/%Y")

    # Fim de semana
    if hoje.weekday() >= 5:
        print(f"NAO_AGENDAR|{data_br}|{dia_semana}|fim_de_semana")
        return 10

    # Feriado / ponto facultativo
    do_dia = feriados.eventos_de_hoje(unicos, base=hoje)
    for ev in do_dia:
        tipo = ev.get("tipo", "")
        if tipo in ("nacional", "estadual"):
            print(f"NAO_AGENDAR|{data_br}|{dia_semana}|{tipo}|{ev.get('nome', '')}")
            return 10
        if contar_pf and tipo == "ponto_facultativo":
            print(f"NAO_AGENDAR|{data_br}|{dia_semana}|{tipo}|{ev.get('nome', '')}")
            return 10

    print(f"AGENDAR|{data_br}|{dia_semana}|dia_util")
    return 0


if __name__ == "__main__":
    sys.exit(main())
