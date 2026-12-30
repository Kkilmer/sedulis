"""Servidor local do Konnix Sedulis + API para configurar a rotina/calend�rio.

Uso:
    py ui_server.py
Abre http://127.0.0.1:8765
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config
import diagnostico
import feriados
import fontes
import historico
import rotina

BASE = Path(__file__).resolve().parent
UI_DIR = BASE / "ui"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))


def _json(handler: BaseHTTPRequestHandler, status: int, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler):
    length = int(handler.headers.get("Content-Length", 0) or 0)
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8"))


def _windows_only_reason() -> str | None:
    if sys.platform != "win32":
        return "Esta ação exige que o painel esteja rodando localmente no Windows para acessar PowerShell, Agendador de Tarefas e Firefox."
    return None


def _run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 120) -> dict:
    try:
        r = subprocess.run(cmd, cwd=str(cwd or BASE), capture_output=True, text=True, timeout=timeout)
        return {"ok": r.returncode == 0, "code": r.returncode, "stdout": r.stdout, "stderr": r.stderr}
    except FileNotFoundError as e:
        return {"ok": False, "code": -1, "stdout": "", "stderr": f"Comando nao encontrado: {e.filename}. Esta acao requer Windows/PowerShell."}
    except Exception as e:
        return {"ok": False, "code": -1, "stdout": "", "stderr": str(e)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # silencioso no console
        return

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return _json(self, 200, {
                "ok": True,
                "app": "konnix-sedulis",
                "platform": sys.platform,
                "windows": sys.platform == "win32",
            })
        if path == "/api/historico":
            try:
                return _json(self, 200, historico.resumo())
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})
        if path == "/api/config":
            return _json(self, 200, config.carregar())
        if path == "/api/calendario/hoje":
            cfg = config.carregar()
            hoje = dt.date.today()
            previa = rotina.previa_hoje(cfg)
            return _json(self, 200, {
                "data": hoje.isoformat(),
                "dia_configurado": previa["dia_configurado"],
                "dia_agendavel": previa["dia_agendavel"],
                "dia_reposicao": previa["dia_reposicao"],
                "motivo": previa["motivo"] or previa["aviso"],
                "bloqueado": previa["bloqueado"],
            })
        if path == "/api/rotina/status":
            try:
                return _json(self, 200, rotina.status_hoje())
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})
        if path == "/api/rotina/previa":
            try:
                cfg = config.carregar()
                return _json(self, 200, rotina.previa_hoje(cfg))
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})
        if path == "/api/pf":
            try:
                return _json(
                    self,
                    200,
                    {
                        "pontos": feriados.carregar_pontos_facultativos(),
                        "sugestoes": fontes.sugestoes_pf(),
                        "noticias": len(fontes.carregar_noticias()),
                    },
                )
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})
        if path == "/api/pf/consulta-web":
            return _json(self, 200, {
                "ultima_consulta": fontes.ultima_consulta_manual(),
                "pontos": feriados.carregar_pontos_facultativos(),
            })
        if path == "/api/calendario/proximos":
            consulta = parse_qs(urlparse(self.path).query)
            atualizar = (consulta.get("atualizar") or ["0"])[0] in ("1", "true", "sim")
            hoje = dt.date.today()
            anos = [hoje.year]
            if hoje.month >= 10:
                anos.append(hoje.year + 1)
            eventos = []
            for ano in anos:
                try:
                    eventos.extend(feriados.coletar_eventos(ano, atualizar=atualizar))
                except Exception:
                    pass
            # dedup entre anos
            vistos = set()
            unicos = []
            for ev in sorted(eventos, key=lambda x: (x.get("data", ""), x.get("nome", ""))):
                chave = (ev.get("data"), ev.get("nome"))
                if chave not in vistos:
                    vistos.add(chave)
                    unicos.append(ev)
            prox = feriados.proximos_eventos(unicos, dias=60, base=hoje)
            return _json(self, 200, {"eventos": prox})

        if path == "/api/calendario/eventos":
            consulta = parse_qs(urlparse(self.path).query)
            try:
                ano = int((consulta.get("ano") or [dt.date.today().year])[0])
            except (TypeError, ValueError):
                ano = dt.date.today().year
            atualizar = (consulta.get("atualizar") or ["0"])[0] in ("1", "true", "sim")
            try:
                eventos = feriados.coletar_eventos(ano, atualizar=atualizar)
            except Exception:
                eventos = []
            saida = []
            for ev in eventos:
                try:
                    d = dt.date.fromisoformat(ev["data"])
                except (KeyError, ValueError):
                    continue
                saida.append({
                    **ev,
                    "dia_semana": feriados.DIAS_SEMANA[d.weekday()],
                    "data_br": d.strftime("%d/%m/%Y"),
                })
            saida.sort(key=lambda x: (x.get("data", ""), x.get("nome", "")))
            return _json(self, 200, {"ano": ano, "eventos": saida})

        # static
        if path == "/":
            path = "/index.html"
        file_path = (UI_DIR / path.lstrip("/")).resolve()
        if not str(file_path).startswith(str(UI_DIR.resolve())) or not file_path.exists() or not file_path.is_file():
            self.send_error(404)
            return
        ctype = "text/plain; charset=utf-8"
        if file_path.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif file_path.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif file_path.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif file_path.suffix == ".svg":
            ctype = "image/svg+xml"
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = _read_json(self)
        except Exception:
            payload = {}

        if path == "/api/config":
            try:
                anterior = config.carregar()
                saved = config.salvar(payload)
                anterior_rotina = anterior.get("rotina", {})
                nova_rotina = saved.get("rotina", {})
                if (
                    sys.platform == "win32"
                    and anterior_rotina.get("agendamento_automatico_ativo")
                    and nova_rotina.get("modo_agendamento") == "manual"
                ):
                    resultado = rotina.configurar_agendamento_automatico(False)
                    if not resultado.get("ok"):
                        return _json(self, 400, resultado)
                    saved = config.carregar()
                return _json(self, 200, {"ok": True, "config": saved})
            except Exception as e:
                return _json(self, 400, {"ok": False, "error": str(e)})

        if path == "/api/rotina/agendar":
            if sys.platform != "win32":
                return _json(
                    self,
                    200,
                    {
                        "ok": False,
                        "modo": "previa",
                        "previa": rotina.previa_hoje(),
                        "error": (
                            "O agendamento real usa schtasks (Agendador de Tarefas "
                            "do Windows) e só funciona no host Windows. Esta é a prévia."
                        ),
                    },
                )
            try:
                code = rotina.agendar_hoje()
                return _json(self, 200, {"ok": code == 0, "code": code})
            except FileNotFoundError as e:
                return _json(self, 200, {"ok": False, "error": f"Comando nao encontrado: {e.filename}. Esta acao requer Windows."})
            except Exception as e:
                return _json(self, 500, {"ok": False, "error": str(e)})

        if path == "/api/rotina/automatico":
            try:
                resultado = rotina.configurar_agendamento_automatico(
                    bool(payload.get("ativar", True)),
                    str(payload.get("hora", "") or ""),
                )
                return _json(self, 200 if resultado.get("ok") else 400, resultado)
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/ponto/diagnostico":
            try:
                cfg = config.carregar()
                p = cfg["ponto"]
                resultado = diagnostico.diagnosticar(
                    str(p.get("url", "")),
                    int(p.get("porta_marionette", 2829) or 2829),
                )
                return _json(self, 200, resultado)
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/ponto/dryrun":
            cfg = config.carregar()
            p = cfg["ponto"]
            if sys.platform != "win32":
                # Sem Firefox e PowerShell locais, entrega o diagnóstico da página.
                diag = diagnostico.diagnosticar(
                    str(p.get("url", "")),
                    int(p.get("porta_marionette", 2829) or 2829),
                )
                return _json(
                    self,
                    200,
                    {
                        "ok": False,
                        "modo": "diagnostico",
                        "diagnostico": diag,
                        "error": (
                            "O DryRun completo precisa de Firefox + PowerShell no "
                            "host Windows. Use o resultado do diagnóstico da página "
                            "como teste alternativo."
                        ),
                    },
                )
            script = BASE / "sedulis_ponto.ps1"
            cmd = [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script),
                "-Matricula", str(p.get("matricula", "")),
                "-Url", str(p.get("url", "")),
                "-LogDir", str(p.get("log_dir", str(BASE / "dados" / "logs"))),
                "-Perfil", str(p.get("perfil", str(BASE / "dados" / "perfil_firefox"))),
                "-Porta", str(int(p.get("porta_marionette", 2829))),
                "-DryRun",
            ]
            ff = str(p.get("firefox", "") or "").strip()
            if ff:
                cmd += ["-Firefox", ff]
            r = _run_cmd(cmd, timeout=180)
            return _json(self, 200, r)

        if path == "/api/pf":
            data = str(payload.get("data", "") or "").strip()
            nome = str(payload.get("nome", "") or "").strip()
            fonte = str(payload.get("fonte", "") or "manual").strip() or "manual"
            link = str(payload.get("link", "") or "").strip()
            if not data or not nome:
                return _json(self, 400, {"ok": False, "error": "Informe a data e o nome do ponto facultativo."})
            try:
                dt.date.fromisoformat(data)
            except ValueError:
                return _json(self, 400, {"ok": False, "error": "Data inválida. Use o formato AAAA-MM-DD."})
            try:
                # Mantém apenas um ponto facultativo por data no cadastro manual.
                feriados.remover_ponto_facultativo(data)
                item = feriados.adicionar_ponto_facultativo(
                    data, nome, fonte=fonte, confirmado=True, link=link
                )
                return _json(self, 200, {
                    "ok": True,
                    "item": item,
                    "pontos": feriados.carregar_pontos_facultativos(),
                    "sugestoes": fontes.sugestoes_pf(),
                })
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/pf/remover":
            data = str(payload.get("data", "") or "").strip()
            nome = payload.get("nome")
            if not data:
                return _json(self, 400, {"ok": False, "error": "Informe a data."})
            try:
                removidos = feriados.remover_ponto_facultativo(data, None if nome is None else str(nome))
                return _json(self, 200, {
                    "ok": True,
                    "removidos": removidos,
                    "pontos": feriados.carregar_pontos_facultativos(),
                    "sugestoes": fontes.sugestoes_pf(),
                })
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/pf/importar":
            try:
                adicionados = fontes.importar_sugestoes_estaduais()
                return _json(self, 200, {
                    "ok": True,
                    "adicionados": adicionados,
                    "total": len(adicionados),
                    "pontos": feriados.carregar_pontos_facultativos(),
                    "sugestoes": fontes.sugestoes_pf(),
                })
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/noticias/atualizar":
            try:
                novas, lista = fontes.atualizar_noticias()
                return _json(self, 200, {
                    "ok": True,
                    "novas": novas,
                    "noticias": len(lista),
                    "pontos": feriados.carregar_pontos_facultativos(),
                    "sugestoes": fontes.sugestoes_pf(),
                })
            except Exception as exc:
                return _json(self, 500, {"ok": False, "error": str(exc)})

        if path == "/api/pf/consultar-web":
            resultado = fontes.consultar_web_pf()
            return _json(self, 200, resultado)

        return _json(self, 404, {"ok": False, "error": "not found"})


def main():
    UI_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"Sedulis: {url}")
    # abre navegador apenas no uso local interativo
    if HOST in ("127.0.0.1", "localhost") and not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
