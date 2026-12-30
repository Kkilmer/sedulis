"""Agendador da rotina di�ria (substitui a l�gica do agendador_rotina.bat).

L� config.json, consulta o calend�rio (feriados/ponto facultativo) e cria
as tarefas do dia no Agendador de Tarefas do Windows.

Uso:
    py rotina.py agendar-hoje
    py rotina.py status
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import random
import subprocess
import sys
from pathlib import Path

import config
import feriados
import fontes

BASE = Path(__file__).resolve().parent

DIAS_SC = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
SC_POR_DOW = {v: k for k, v in DIAS_SC.items()}
DIA_NOME = {0: "SEG", 1: "TER", 2: "QUA", 3: "QUI", 4: "SEX", 5: "SAB", 6: "DOM"}


def _log(log_file: Path, msg: str) -> None:
    print(msg)
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(msg + "\n")
    except Exception:
        pass


def _atualizar_fontes_calendario(log_file: Path, hoje: dt.date) -> None:
    """Atualiza feriados e procura novos atos estaduais antes de agendar."""
    inicio = hoje - dt.timedelta(days=hoje.weekday())
    fim = inicio + dt.timedelta(days=6)
    anos = range(inicio.year, fim.year + 1)
    for ano in anos:
        try:
            eventos = feriados.coletar_eventos(ano, atualizar=True)
            _log(log_file, f"[WEB] Calendário de {ano} atualizado; {len(eventos)} evento(s) confirmado(s).")
        except Exception as exc:
            _log(log_file, f"[WEB] Não foi possível atualizar feriados de {ano}: {exc}. Usando os dados locais disponíveis.")

    antes = {
        (item.get("data"), item.get("nome"))
        for item in feriados.carregar_pontos_facultativos()
    }
    try:
        novas, noticias = fontes.atualizar_noticias(limite=60)
        depois = feriados.carregar_pontos_facultativos()
        adicionados = [
            item for item in depois
            if (item.get("data"), item.get("nome")) not in antes
        ]
        resumo = (
            f"{novas} notícia(s) nova(s), "
            f"{len(adicionados)} ponto(s) facultativo(s) estadual(is) incluído(s)."
        )
        if fontes.ULTIMOS_ERROS_BUSCA:
            _log(
                log_file,
                "[WEB] Busca parcial: " + resumo + " Fontes indisponíveis: "
                + "; ".join(fontes.ULTIMOS_ERROS_BUSCA),
            )
        else:
            _log(
                log_file,
                "[WEB] Busca concluída em notícias e fontes oficiais da Paraíba: " + resumo,
            )
    except Exception as exc:
        _log(
            log_file,
            f"[WEB] Busca de novos pontos facultativos falhou: {exc}. "
            "A rotina seguirá com os eventos locais já cadastrados.",
        )


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    # schtasks/PowerShell emitem no codepage do console; errors='replace'
    # evita que um caractere acentuado derrube a leitura da mensagem de erro.
    return subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="cp1252", errors="replace",
    )


def _schtasks(args: list[str]) -> subprocess.CompletedProcess:
    """Chama schtasks pelo caminho absoluto, sem depender do PATH do processo."""
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    exe = Path(system_root) / "System32" / "schtasks.exe"
    return _run([str(exe)] + args)


def _detalhe_erro(resultado: subprocess.CompletedProcess, fallback: str) -> str:
    """Mensagem de erro com código de saída e saída real do comando."""
    texto = " ".join((resultado.stderr or resultado.stdout or "").split())
    base = f"{fallback} (código {resultado.returncode})"
    if texto:
        return f"{base}: {texto}"
    return base + ". Sem mensagem do Windows; reinicie o painel com iniciar_ui.bat e tente novamente."


def _tarefa_nome(prefixo: str, dia_sc: str, sufixo: str) -> str:
    return f"{prefixo}_{dia_sc}_{sufixo}"


def _remover_tarefas(prefixo: str) -> None:
    for dia in DIAS_SC.keys():
        # remove janelas comuns (0800/1200/1330/1630) e tamb�m qualquer sufixo conhecido
        for sufixo in ("0800", "1200", "1330", "1630"):
            _schtasks(["/delete", "/tn", _tarefa_nome(prefixo, dia, sufixo), "/f"])


def _dia_configurado(cfg: dict, hoje: dt.date) -> bool:
    rotina = cfg["rotina"]
    dia_sc = SC_POR_DOW[hoje.weekday()]
    dias = [str(d).upper() for d in rotina.get("dias_semana", [])]
    bloqueados = [str(d).upper() for d in rotina.get("dias_bloqueados", [])]
    return dia_sc in dias and dia_sc not in bloqueados


def _motivo_bloqueio_calendario(cfg: dict, hoje: dt.date) -> str | None:
    rotina = cfg["rotina"]
    if not rotina.get("pular_feriado", True) and not rotina.get("pular_ponto_facultativo", True):
        return None

    try:
        eventos, erro = _eventos_periodo(hoje, hoje)
    except Exception as exc:
        # fail-open: nao bloqueia se o calendario falhar
        return f"__WARN__Falha ao consultar calendario: {exc}"
    if erro:
        return erro
    return _motivo_evento_data(cfg, hoje, eventos)


def _eventos_periodo(inicio: dt.date, fim: dt.date) -> tuple[list[dict], str | None]:
    eventos: list[dict] = []
    try:
        for ano in range(inicio.year, fim.year + 1):
            eventos.extend(feriados.coletar_eventos(ano, atualizar=False))
    except Exception as exc:
        return [], f"__WARN__Falha ao consultar calendario: {exc}"
    vistos: set[tuple[str, str]] = set()
    unicos = []
    for ev in sorted(eventos, key=lambda x: (x.get("data", ""), x.get("nome", ""))):
        k = (ev.get("data", ""), ev.get("nome", ""))
        if k not in vistos:
            vistos.add(k)
            unicos.append(ev)
    return unicos, None


def _motivo_evento_data(cfg: dict, data: dt.date, eventos: list[dict]) -> str | None:
    rotina = cfg["rotina"]
    for ev in feriados.eventos_de_hoje(eventos, base=data):
        tipo = ev.get("tipo", "")
        nome = ev.get("nome", "")
        if rotina.get("pular_feriado", True) and tipo in ("nacional", "estadual"):
            return f"{tipo}: {nome}"
        if rotina.get("pular_ponto_facultativo", True) and tipo == "ponto_facultativo":
            return f"ponto_facultativo: {nome}"
    return None


def _dia_tem_tarefas(log_dir: Path, prefixo: str, data: dt.date) -> bool:
    arquivo = log_dir / f"agendador_{data:%Y%m%d}.log"
    if not arquivo.is_file():
        return False
    token = f"_{SC_POR_DOW[data.weekday()]}_"
    try:
        return any(
            linha.startswith("[OK]") and prefixo in linha and token in linha
            for linha in arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
        )
    except OSError:
        return False


def _reposicoes_semana(cfg: dict, hoje: dt.date) -> dict[dt.date, str]:
    """Escolhe dias nao bloqueados para repor feriados/PFs desta semana."""
    rotina = cfg["rotina"]
    if not rotina.get("pular_feriado", True) and not rotina.get("pular_ponto_facultativo", True):
        return {}

    inicio = hoje - dt.timedelta(days=hoje.weekday())
    fim = inicio + dt.timedelta(days=6)
    datas = [inicio + dt.timedelta(days=i) for i in range(7)]
    permitidos = {str(d).upper() for d in rotina.get("dias_semana", [])}
    bloqueados = {str(d).upper() for d in rotina.get("dias_bloqueados", [])}
    base = [d for d in datas if SC_POR_DOW[d.weekday()] in permitidos and SC_POR_DOW[d.weekday()] not in bloqueados]
    if not base:
        return {}

    prefixo = str(rotina.get("prefixo_tarefa", "RotinaDiariaHoje"))
    log_dir = Path(rotina.get("log_dir", BASE / "dados" / "logs"))
    eventos, erro = _eventos_periodo(inicio, fim)
    if erro:
        return {}
    perdidos = [(d, _motivo_evento_data(cfg, d, eventos)) for d in base]
    perdidos = [
        (d, motivo) for d, motivo in perdidos
        if motivo and not _dia_tem_tarefas(log_dir, prefixo, d)
    ]
    if not perdidos:
        return {}

    primeiro_perdido = min(d for d, _ in perdidos)
    candidatos = [
        d for d in datas
        if d > primeiro_perdido
        and SC_POR_DOW[d.weekday()] not in permitidos
        and SC_POR_DOW[d.weekday()] not in bloqueados
        and not _motivo_evento_data(cfg, d, eventos)
    ]
    reposicoes: dict[dt.date, str] = {}
    indice_perdido = 0
    for data in candidatos:
        if indice_perdido >= len(perdidos):
            break
        if data < hoje and not _dia_tem_tarefas(log_dir, prefixo, data):
            # Se a reposicao passada nao chegou a ser preparada, o proximo
            # dia elegivel assume o lugar dela.
            continue
        dia_origem, motivo = perdidos[indice_perdido]
        reposicoes[data] = f"Reposição de {DIA_NOME[dia_origem.weekday()]}: {_texto_motivo(motivo)}"
        indice_perdido += 1
    return reposicoes


def _dia_agendavel(cfg: dict, hoje: dt.date) -> tuple[bool, str | None, bool]:
    rotina = cfg["rotina"]
    dia_sc = SC_POR_DOW[hoje.weekday()]
    bloqueados = {str(d).upper() for d in rotina.get("dias_bloqueados", [])}
    if not rotina.get("habilitada", True):
        return False, "rotina desabilitada na configuração", False
    if dia_sc in bloqueados:
        return False, "dia marcado como bloqueado", False

    motivo = _motivo_bloqueio_calendario(cfg, hoje)
    if _dia_configurado(cfg, hoje):
        return (not motivo or motivo.startswith("__WARN__")), motivo, False
    reposicao = _reposicoes_semana(cfg, hoje).get(hoje)
    if reposicao:
        return True, reposicao, True
    return False, motivo or "dia não está nos dias permitidos e não é reposição desta semana", False


def _texto_motivo(motivo: str | None) -> str:
    """Transforma o código interno em texto amigável para a UI."""
    if not motivo:
        return ""
    if motivo.startswith("__WARN__"):
        return "Aviso: " + motivo[len("__WARN__"):]
    if ":" in motivo:
        tipo, nome = motivo.split(":", 1)
        rotulos = {
            "nacional": "Feriado nacional",
            "estadual": "Feriado estadual",
            "ponto_facultativo": "Ponto facultativo",
        }
        return f"{rotulos.get(tipo, tipo)} — {nome.strip()}"
    return motivo


def previa_hoje(cfg: dict | None = None) -> dict:
    """Calcula, sem tocar no Windows, o que o 'Agendar hoje' faria.

    Usada como conferência em sistemas sem `schtasks` e antes de criar tarefas
    no Windows.
    """
    cfg = cfg or config.carregar()
    rotina = cfg["rotina"]
    hoje = dt.date.today()
    dia_sc = SC_POR_DOW[hoje.weekday()]
    dia_nome = DIA_NOME[hoje.weekday()]
    prefixo = str(rotina.get("prefixo_tarefa", "RotinaDiariaHoje"))
    habilitada = bool(rotina.get("habilitada", True))
    dia_ok = _dia_configurado(cfg, hoje)
    agendavel, motivo_dia, reposicao = _dia_agendavel(cfg, hoje)

    motivo = None if reposicao else motivo_dia
    aviso = ""
    if motivo and motivo.startswith("__WARN__"):
        aviso = _texto_motivo(motivo)
        motivo = None

    bloqueado = not agendavel
    if not habilitada:
        situacao = "Rotina desabilitada na configuração"
    elif dia_sc in [str(d).upper() for d in rotina.get("dias_bloqueados", [])]:
        situacao = f"Hoje ({dia_nome}/{dia_sc}) está marcado como dia bloqueado"
    elif reposicao:
        situacao = motivo_dia or "Dia de reposição por feriado/ponto facultativo"
    elif not agendavel and motivo:
        situacao = _texto_motivo(motivo)
    elif not dia_ok:
        situacao = f"Hoje ({dia_nome}/{dia_sc}) não está nos dias configurados"
    elif motivo:
        situacao = _texto_motivo(motivo)
    else:
        situacao = "Rotina liberada — as tarefas seriam criadas"

    janelas_saida: list[dict] = []
    rng = random.Random(hoje.toordinal())
    for janela in rotina.get("janelas", []):
        nome = str(janela.get("nome", "janela"))
        hora = int(janela.get("hora", 8))
        minuto = int(janela.get("minuto", 0))
        dmin = int(janela.get("delta_min", 0))
        dmax = int(janela.get("delta_max", 0))
        delta = rng.randint(min(dmin, dmax), max(dmin, dmax))
        alvo = dt.datetime.combine(hoje, dt.time(hora, minuto)) + dt.timedelta(minutes=delta)
        janelas_saida.append(
            {
                "nome": nome,
                "habilitada": bool(janela.get("habilitada", True)),
                "hora_base": f"{hora:02d}:{minuto:02d}",
                "delta": delta,
                "hora_prevista": alvo.strftime("%H:%M"),
                "tarefa": _tarefa_nome(prefixo, dia_sc, nome),
            }
        )

    return {
        "data": hoje.isoformat(),
        "data_br": hoje.strftime("%d/%m/%Y"),
        "dia_semana": feriados.DIAS_SEMANA[hoje.weekday()],
        "dia_sc": dia_sc,
        "dia_nome": dia_nome,
        "habilitada": habilitada,
        "dia_configurado": dia_ok,
        "dia_agendavel": agendavel,
        "dia_reposicao": reposicao,
        "bloqueado": bloqueado,
        "motivo": _texto_motivo(motivo_dia or motivo) if (motivo_dia or motivo) else "",
        "situacao": situacao,
        "aviso": aviso,
        "prefixo": prefixo,
        "programa": str(config.caminho_programa(cfg)),
        "janelas": janelas_saida,
        "qtd_tarefas": 0 if bloqueado else sum(1 for j in janelas_saida if j["habilitada"]),
        "agendador": "schtasks (Agendador de Tarefas do Windows)",
    }


def status_hoje(cfg: dict | None = None) -> dict:
    """Status das tarefas de hoje no Agendador do Windows.

    Fora do Windows devolve a prévia calculada, para que o botão 'Ver status'
    também seja útil fora do Windows.
    """
    cfg = cfg or config.carregar()
    previa = previa_hoje(cfg)
    prefixo = previa["prefixo"]
    dia_sc = previa["dia_sc"]
    resposta = {
        "config": cfg,
        "programa": previa["programa"],
        "prefixo": prefixo,
        "dia_sc": dia_sc,
        "data": previa["data"],
        "data_br": previa["data_br"],
        "dia_semana": previa["dia_semana"],
        "windows": sys.platform == "win32",
        "disponivel": sys.platform == "win32",
        "fonte": "schtasks" if sys.platform == "win32" else "prévia (fora do Windows)",
        "tarefas": [],
        "tarefas_info": [],
        "automatico_nome": f"{prefixo}_GERADOR_DIARIO",
        "automatico_hora": cfg["rotina"].get("hora_automacao", "06:00"),
        "automatico_ativo": False,
        "previa": previa,
    }

    if sys.platform != "win32":
        resposta["observacao"] = (
            "Fora do Windows não existe Agendador de Tarefas do Windows. "
            "Esta é a prévia das tarefas que seriam criadas hoje no host Windows."
        )
        return resposta

    gerador = _schtasks(["/Query", "/TN", resposta["automatico_nome"], "/FO", "CSV", "/NH"])
    resposta["automatico_ativo"] = gerador.returncode == 0

    r = _schtasks(["/Query", "/FO", "CSV"])
    if r.returncode != 0:
        resposta["observacao"] = _detalhe_erro(r, "Não foi possível consultar o Agendador de Tarefas")
        return resposta

    try:
        linhas = list(csv.reader(r.stdout.splitlines()))
    except Exception as exc:
        resposta["observacao"] = f"Falha ao interpretar a saída do schtasks: {exc}"
        return resposta

    token = f"_{dia_sc}_"
    for linha in linhas[1:]:
        if not linha:
            continue
        nome = (linha[0] or "").strip()
        if prefixo not in nome or token not in nome:
            continue
        proxima = (linha[1] or "").strip() if len(linha) > 1 else ""
        status = (linha[2] or "").strip() if len(linha) > 2 else ""
        resposta["tarefas"].append(nome)
        resposta["tarefas_info"].append(
            {"nome": nome, "proxima": proxima, "status": status}
        )

    if not resposta["tarefas"]:
        resposta["observacao"] = (
            f"Nenhuma tarefa de hoje (prefixo {prefixo}, dia {dia_sc}) foi "
            "encontrada no Agendador. Use 'Agendar hoje' para criá-las."
        )
    return resposta


def configurar_agendamento_automatico(ativar: bool, hora: str | None = None) -> dict:
    """Instala ou remove o job diário que prepara as janelas no Windows."""
    if sys.platform != "win32":
        return {"ok": False, "error": "O job automático exige o host Windows e o Agendador de Tarefas."}

    cfg = config.carregar()
    rotina_cfg = cfg["rotina"]
    prefixo = str(rotina_cfg.get("prefixo_tarefa", "RotinaDiariaHoje"))
    nome_tarefa = f"{prefixo}_GERADOR_DIARIO"

    if not ativar:
        consulta = _schtasks(["/Query", "/TN", nome_tarefa])
        if consulta.returncode == 0:
            removida = _schtasks(["/Delete", "/TN", nome_tarefa, "/F"])
            if removida.returncode != 0:
                return {"ok": False, "error": _detalhe_erro(removida, "Não foi possível remover o job automático")}
        rotina_cfg["modo_agendamento"] = "manual"
        rotina_cfg["agendamento_automatico_ativo"] = False
        config.salvar(cfg)
        return {"ok": True, "modo_agendamento": "manual", "tarefa": nome_tarefa}

    horario = str(hora or rotina_cfg.get("hora_automacao", "06:00"))
    try:
        dt.datetime.strptime(horario, "%H:%M")
    except ValueError:
        return {"ok": False, "error": "Informe o horário automático no formato HH:MM."}

    script = BASE / "rotina.py"
    comando = f'"{sys.executable}" "{script}" agendar-hoje'
    criado = _schtasks([
        "/Create", "/TN", nome_tarefa,
        "/TR", comando, "/SC", "DAILY", "/ST", horario, "/F",
    ])
    if criado.returncode != 0:
        return {"ok": False, "error": _detalhe_erro(criado, "Não foi possível criar o job automático")}

    # Tenta executar o job mesmo se o horário diário passar enquanto o PC
    # estiver desligado ou reiniciando. O Windows não liga um PC desligado,
    # mas inicia a tarefa perdida quando o Agendador voltar a ficar disponível.
    nome_ps = nome_tarefa.replace("'", "''")
    ajustar_configuracao = (
        f"$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable; "
        f"Set-ScheduledTask -TaskName '{nome_ps}' -Settings $settings | Out-Null"
    )
    configurada = _run(
        ["powershell.exe", "-NoProfile", "-Command", ajustar_configuracao]
    )
    if configurada.returncode != 0:
        _schtasks(["/Delete", "/TN", nome_tarefa, "/F"])
        return {"ok": False, "error": _detalhe_erro(configurada, "Falha ao configurar a retomada após horário perdido")}

    rotina_cfg["modo_agendamento"] = "automatico"
    rotina_cfg["agendamento_automatico_ativo"] = True
    rotina_cfg["hora_automacao"] = horario
    config.salvar(cfg)
    return {"ok": True, "modo_agendamento": "automatico", "hora": horario, "tarefa": nome_tarefa}


def agendar_hoje() -> int:
    cfg = config.carregar()
    rotina = cfg["rotina"]
    hoje = dt.date.today()
    agora = dt.datetime.now()
    log_dir = Path(rotina.get("log_dir", BASE / "dados" / "logs"))
    log_file = log_dir / f"agendador_{hoje:%Y%m%d}.log"
    prefixo = str(rotina.get("prefixo_tarefa", "RotinaDiariaHoje"))
    dia_sc = SC_POR_DOW[hoje.weekday()]
    dia_nome = DIA_NOME[hoje.weekday()]

    _log(log_file, "==================================================")
    _log(log_file, "agendador_rotina (python/calendario_pb)")
    _log(log_file, f"Iniciado em: {agora:%d/%m/%Y %H:%M:%S}")
    _log(log_file, "==================================================")

    if not rotina.get("habilitada", True):
        _log(log_file, "[AVISO] Rotina desabilitada na config. Encerrando.")
        return 0

    _atualizar_fontes_calendario(log_file, hoje)

    liberado, motivo_dia, reposicao = _dia_agendavel(cfg, hoje)
    if not liberado:
        bloqueados = [str(d).upper() for d in rotina.get("dias_bloqueados", [])]
        if dia_sc in bloqueados:
            motivo_skip = "marcado como dia bloqueado"
        elif _dia_configurado(cfg, hoje) and motivo_dia:
            motivo_skip = _texto_motivo(motivo_dia)
        else:
            motivo_skip = "nao esta nos dias permitidos e nao ha reposicao pendente"
        _log(log_file, f"[AVISO] Hoje ({dia_nome}/{dia_sc}) {motivo_skip}. Encerrando.")
        _log(log_file, "==================================================")
        return 0

    if reposicao:
        if _dia_tem_tarefas(log_dir, prefixo, hoje):
            _log(log_file, f"[REPOSICAO] {motivo_dia}; as tarefas deste dia ja foram preparadas.")
            return 0
        _log(log_file, f"[REPOSICAO] Hoje ({dia_nome}/{dia_sc}) sera usado como reposicao: {motivo_dia}.")

    _log(log_file, f"Dia detectado: {dia_nome} ({dia_sc})")

    # checa calendario (feriado / ponto facultativo)
    motivo = _motivo_bloqueio_calendario(cfg, hoje)
    if motivo and motivo.startswith("__WARN__"):
        _log(log_file, f"[CALENDARIO] Aviso: {motivo[len('__WARN__'):]}")
        _log(log_file, "[CALENDARIO] Seguindo sem bloqueio de calendario.")
        motivo = None

    # limpa tarefas antigas (evita lixo de dias anteriores)
    _log(log_file, "Removendo tarefas antigas MON/TUE/WED/THU/FRI/SAT/SUN...")
    _remover_tarefas(prefixo)
    _log(log_file, "Tarefas antigas removidas.")

    if motivo:
        _log(log_file, f"[CALENDARIO] {motivo}")
        _log(log_file, "[AVISO] Agendamento pulado (feriado/ponto facultativo).")
        _log(log_file, "==================================================")
        return 0

    programa = str(config.caminho_programa(cfg))
    janelas = rotina.get("janelas", [])
    janelas = [j for j in janelas if bool(j.get("habilitada", True))]
    if not janelas:
        _log(log_file, "[AVISO] Nenhuma janela habilitada. Nada a agendar.")
        return 0

    _log(log_file, "--------------------------------------------------")
    for j in janelas:
        nome = str(j.get("nome", "janela"))
        hora = int(j.get("hora", 8))
        minuto = int(j.get("minuto", 0))
        dmin = int(j.get("delta_min", 0))
        dmax = int(j.get("delta_max", 0))
        delta = random.randint(min(dmin, dmax), max(dmin, dmax))
        alvo = dt.datetime.combine(hoje, dt.time(hora, minuto)) + dt.timedelta(minutes=delta)
        if alvo <= dt.datetime.now():
            _log(log_file, f"[AVISO] Janela {nome} prevista para {alvo:%H:%M} ja passou; ignorada.")
            continue
        hora_exec = alvo.strftime("%H:%M")
        tn = _tarefa_nome(prefixo, dia_sc, nome)
        r = _schtasks(["/create", "/tn", tn, "/tr", programa, "/sc", "ONCE", "/st", hora_exec, "/f"])
        if r.returncode != 0:
            detalhe = _detalhe_erro(r, "Falha ao criar tarefa")
            _log(log_file, f"[ERRO] {tn} horario={hora_exec} delta={delta}min :: {detalhe}")
        else:
            _log(log_file, f"[OK] {tn} horario={hora_exec} delta={delta}min")

    _log(log_file, "--------------------------------------------------")
    _log(log_file, "Todas as tarefas criadas.")
    _log(log_file, f"Log salvo em: {log_file}")
    _log(log_file, "==================================================")
    return 0


def mostrar_status() -> int:
    cfg = config.carregar()
    status = status_hoje(cfg)
    previa = status["previa"]
    print(f"Prefixo: {status['prefixo']}")
    print(f"Programa: {status['programa']}")
    print(f"Dias: {','.join(cfg['rotina'].get('dias_semana', []))}")
    print(f"Pular feriado: {cfg['rotina'].get('pular_feriado')}")
    print(f"Pular ponto facultativo: {cfg['rotina'].get('pular_ponto_facultativo')}")
    print(f"Hoje: {status['data_br']} ({status['dia_semana']} / {status['dia_sc']})")
    print(f"Situação: {previa['situacao']}")
    if status["disponivel"]:
        print(f"Tarefas de hoje encontradas: {len(status['tarefas'])}")
        for item in status["tarefas_info"]:
            print(f"  {item['nome']} | próxima: {item['proxima']} | {item['status']}")
    else:
        print("Modo prévia (fora do Windows):")
        for janela in previa["janelas"]:
            print(f"  {janela['tarefa']} | prevista: {janela['hora_prevista']}")
    if status.get("observacao"):
        print(status["observacao"])
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Agendador da rotina (calendario_pb)")
    ap.add_argument("cmd", nargs="?", default="agendar-hoje", choices=["agendar-hoje", "status"])
    args = ap.parse_args()
    if args.cmd == "status":
        return mostrar_status()
    return agendar_hoje()


if __name__ == "__main__":
    sys.exit(main())
