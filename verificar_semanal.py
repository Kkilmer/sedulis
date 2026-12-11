"""Verificação semanal de feriados e pontos facultativos da Paraíba.

O que faz em cada execução:
  1. Atualiza o cache dos feriados nacionais (BrasilAPI) do ano atual e, no
     fim do ano, também do ano seguinte.
  2. Lê o RSS de notícias e guarda como *candidatos* de ponto facultativo.
  3. Monta a lista de eventos (feriados + pontos facultativos confirmados)
     dos próximos 45 dias.
  4. Grava um relatório em Markdown e um log.
  5. Se houver novidade, mostra um balão de notificação do Windows.

Uso:
    py verificar_semanal.py                 # roda agora
    py verificar_semanal.py --sem-notificar # não mostra balão
    py verificar_semanal.py --sem-atualizar # usa só o cache local (offline)

O agendamento semanal é feito pelo agendar.ps1 / botão do painel.
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import traceback

import feriados
import fontes

RELATORIOS = feriados.DADOS / "relatorios"
LOGS = feriados.DADOS / "logs"
JANELA_DIAS = 45
ALERTA_PF_DIAS = 14


def _preparar_pastas() -> None:
    RELATORIOS.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)


def _log(mensagem: str) -> None:
    _preparar_pastas()
    caminho = LOGS / f"verificacao_{dt.date.today():%Y%m%d}.log"
    linha = f"[{dt.datetime.now():%H:%M:%S}] {mensagem}"
    print(linha)
    try:
        with caminho.open("a", encoding="utf-8") as fh:
            fh.write(linha + "\n")
    except Exception:
        pass


def _notificar_windows(titulo: str, texto: str) -> None:
    """Balão de notificação nativo via PowerShell (sem dependências)."""
    t = titulo.replace("'", "").replace('"', "").replace("\n", " ")[:80]
    x = texto.replace("'", "").replace('"', "").replace("\n", " ")[:250]
    script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.ShowBalloonTip(10000, '{t}', '{x}', [System.Windows.Forms.ToolTipIcon]::Info)
Start-Sleep -Seconds 6
$n.Dispose()
"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            timeout=30,
            capture_output=True,
        )
    except Exception as exc:
        _log(f"AVISO falha ao notificar: {exc}")


def _montar_relatorio(resumo: dict) -> str:
    linhas = [
        "# Konnix Sedulis — verificação semanal",
        "",
        f"Execução: {resumo['quando']}",
        "",
        f"## Próximos {JANELA_DIAS} dias",
        "",
    ]
    eventos = resumo["eventos"]
    if eventos:
        linhas += ["| Data | Dia | Evento | Tipo | Fonte |", "|---|---|---|---|---|"]
        for ev in eventos:
            linhas.append(
                f"| {ev['data_br']} | {ev['dia_semana']} | {ev['nome']} | "
                f"{ev['tipo']} | {ev['fonte']} |"
            )
    else:
        linhas.append("_Nenhum feriado ou ponto facultativo nos próximos dias._")

    linhas += ["", "## Ponto facultativo nos próximos dias", ""]
    pfs = [e for e in eventos if e["tipo"] == "ponto_facultativo"]
    if pfs:
        for ev in pfs:
            linhas.append(f"- **{ev['data_br']}** ({ev['dia_semana']}) — {ev['nome']}")
    else:
        linhas.append("_Nenhum ponto facultativo confirmado na janela._")

    linhas += ["", "## Novidades de notícias", ""]
    if resumo["noticias_novas"]:
        linhas.append(f"- {resumo['noticias_novas']} matéria(s) nova(s) sobre ponto facultativo.")
        for n in resumo["noticias_recentes"]:
            linhas.append(f"  - {n.get('publicado') or '?'} — {n['titulo']} ({n.get('fonte') or '?'})")
    else:
        linhas.append("_Nenhuma notícia nova desde a última execução._")

    if resumo.get("erros"):
        linhas += ["", "## Avisos", ""]
        linhas += [f"- {e}" for e in resumo["erros"]]

    linhas += [
        "",
        "---",
        "Confirme os candidatos no painel (`painel.py`). "
        "Fonte de feriados: BrasilAPI + Wikipédia; notícias: Google News RSS.",
        "",
    ]
    return "\n".join(linhas)


def executar(notificar: bool = True, atualizar: bool = True) -> dict:
    """Roda a verificação e devolve um resumo (usado também pelo painel)."""
    _preparar_pastas()
    hoje = dt.date.today()
    _log("Iniciando verificação semanal")

    anos = [hoje.year]
    if hoje.month >= 10:
        anos.append(hoje.year + 1)

    # Primeiro atualiza as notícias: decretos estaduais com data explícita
    # entram automaticamente como pontos facultativos confirmados.
    noticias_novas = 0
    noticias: list[dict] = []
    if atualizar:
        try:
            noticias_novas, noticias = fontes.atualizar_noticias()
        except Exception as exc:
            erros.append(f"notícias: {exc}")
            _log(f"ERRO ao buscar notícias: {exc}")
            noticias = fontes.carregar_noticias()
    else:
        noticias = fontes.carregar_noticias()

    eventos: list[dict] = []
    for ano in anos:
        try:
            eventos.extend(feriados.coletar_eventos(ano, atualizar=atualizar))
            erros.extend(feriados.ULTIMOS_ERROS)
        except Exception as exc:
            erros.append(f"{ano}: {exc}")
            _log(f"ERRO ao coletar {ano}: {exc}")

    # dedup entre anos
    vistos: set[tuple[str, str]] = set()
    unicos = []
    for ev in sorted(eventos, key=lambda x: (x["data"], x["nome"])):
        chave = (ev["data"], ev["nome"])
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(ev)

    proximos = feriados.proximos_eventos(unicos, dias=JANELA_DIAS, base=hoje)
    pfs_proximos = [e for e in proximos if e["tipo"] == "ponto_facultativo"]
    pfs_alerta = [
        e for e in pfs_proximos
        if dt.date.fromisoformat(e["data"]) <= hoje + dt.timedelta(days=ALERTA_PF_DIAS)
    ]

    resumo = {
        "quando": dt.datetime.now().strftime("%d/%m/%Y %H:%M"),
        "eventos": proximos,
        "pfs_proximos": pfs_proximos,
        "noticias_novas": noticias_novas,
        "noticias_recentes": [n for n in noticias if n.get("status") == "novo"][:5],
        "erros": erros,
    }

    relatorio = _montar_relatorio(resumo)
    caminho_rel = RELATORIOS / f"relatorio_{hoje:%Y%m%d}.md"
    caminho_rel.write_text(relatorio, encoding="utf-8")
    _log(f"Relatório salvo em {caminho_rel}")
    _log(
        f"Eventos nos próximos {JANELA_DIAS}d: {len(proximos)} | "
        f"pontos facultativos: {len(pfs_proximos)} | notícias novas: {noticias_novas}"
    )

    if notificar and (noticias_novas > 0 or pfs_alerta):
        if pfs_alerta:
            primeiro = pfs_alerta[0]
            texto = (
                f"Ponto facultativo em {primeiro['data_br']} "
                f"({primeiro['dia_semana']}): {primeiro['nome']}"
            )
        else:
            texto = f"{noticias_novas} notícia(s) nova(s) sobre ponto facultativo na PB."
        _notificar_windows("Konnix Sedulis", texto)

    _log("Verificação concluída")
    return resumo


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verificação semanal de feriados e pontos facultativos da Paraíba."
    )
    parser.add_argument("--sem-notificar", action="store_true", help="não mostra balão")
    parser.add_argument(
        "--sem-atualizar", action="store_true", help="não baixa nada; usa só o cache"
    )
    args = parser.parse_args()

    try:
        resumo = executar(
            notificar=not args.sem_notificar,
            atualizar=not args.sem_atualizar,
        )
    except Exception:
        _log("ERRO FATAL:\n" + traceback.format_exc())
        return 1

    print()
    print(f"Próximos {JANELA_DIAS} dias:")
    if not resumo["eventos"]:
        print("  (nada)")
    for ev in resumo["eventos"]:
        marca = "  *" if ev["tipo"] == "ponto_facultativo" else "   "
        print(f"{marca} {ev['data_br']} {ev['dia_semana']:<8} {ev['nome']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
