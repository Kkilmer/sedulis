"""Painel do Calendário Paraíba (interface gráfica em Tkinter).

Mostra:
  - os feriados e pontos facultativos dos próximos dias;
  - os pontos facultativos confirmados (com inclusão/remoção manual);
  - as notícias sobre ponto facultativo ainda não confirmadas;
  - botões para atualizar agora e para (des)agendar a verificação semanal
    no Agendador de Tarefas do Windows.

Rode com:  pyw painel.py   (ou pelo iniciar_painel.bat)
"""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import feriados
import fontes
import verificar_semanal

BASE = feriados.BASE
AGENDAR_PS1 = BASE / "agendar.ps1"
TITULO = "Konnix Sedulis — calendário, ponto e rotina"


def _executar_ps1(acao: str) -> tuple[bool, str]:
    """Chama agendar.ps1 e devolve (ok, mensagem)."""
    try:
        proc = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(AGENDAR_PS1), "-Acao", acao,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        saida = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, saida.strip()
    except Exception as exc:
        return False, str(exc)


class Painel(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITULO)
        self.geometry("1080x640")
        self.minsize(900, 540)

        self.eventos: list[dict] = []
        self.noticias: list[dict] = []
        self._ocupado = False

        self._montar_cabecalho()
        self._montar_abas()
        self._montar_rodape()
        self.atualizar_telas()

    # ------------------------------------------------------------------ UI
    def _montar_cabecalho(self) -> None:
        frame = ttk.Frame(self, padding=(10, 8))
        frame.pack(fill="x")

        ttk.Label(
            frame, text=TITULO, font=("Segoe UI", 13, "bold")
        ).pack(side="left")

        botoes = ttk.Frame(frame)
        botoes.pack(side="right")
        ttk.Button(botoes, text="Atualizar agora", command=self.atualizar_agora).pack(
            side="left", padx=3
        )
        ttk.Button(botoes, text="Agendar semanal", command=self.agendar).pack(
            side="left", padx=3
        )
        ttk.Button(
            botoes, text="Remover agendamento", command=self.remover_agendamento
        ).pack(side="left", padx=3)
        ttk.Button(
            botoes, text="Abrir relatórios", command=self.abrir_relatorios
        ).pack(side="left", padx=3)

    def _montar_abas(self) -> None:
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        # Aba 1 — próximos dias
        self.tab_prox = ttk.Frame(self.abas)
        self.abas.add(self.tab_prox, text="Próximos 60 dias")
        self.tree_prox = self._criar_tree(
            self.tab_prox,
            colunas=(
                ("data", "Data", 90),
                ("dia", "Dia", 90),
                ("evento", "Evento", 430),
                ("tipo", "Tipo", 130),
                ("fonte", "Fonte", 220),
            ),
            altura=18,
        )
        self.tree_prox.tag_configure("feriado", background="#ffe3e3")
        self.tree_prox.tag_configure("pf", background="#fff6cc")

        # Aba 2 — pontos facultativos
        self.tab_pf = ttk.Frame(self.abas)
        self.abas.add(self.tab_pf, text="Pontos facultativos")
        barra = ttk.Frame(self.tab_pf)
        barra.pack(fill="x", pady=4)
        ttk.Button(barra, text="Adicionar manualmente", command=self.adicionar_pf).pack(
            side="left", padx=3
        )
        ttk.Button(barra, text="Remover selecionado", command=self.remover_pf).pack(
            side="left", padx=3
        )
        self.tree_pf = self._criar_tree(
            self.tab_pf,
            colunas=(
                ("data", "Data", 90),
                ("dia", "Dia", 90),
                ("evento", "Evento", 430),
                ("fonte", "Fonte", 300),
            ),
            altura=16,
        )
        self.tree_pf.tag_configure("pf", background="#fff6cc")

        # Aba 3 — notícias
        self.tab_not = ttk.Frame(self.abas)
        self.abas.add(self.tab_not, text="Notícias (candidatos)")
        barra2 = ttk.Frame(self.tab_not)
        barra2.pack(fill="x", pady=4)
        ttk.Label(
            barra2,
            text="Decretos não saem em API. Confirme a data de uma notícia para virar evento.",
        ).pack(side="left", padx=3)
        ttk.Button(
            barra2, text="Confirmar como ponto facultativo", command=self.confirmar_noticia
        ).pack(side="right", padx=3)
        ttk.Button(barra2, text="Descartar", command=self.descartar_noticia).pack(
            side="right", padx=3
        )
        self.tree_not = self._criar_tree(
            self.tab_not,
            colunas=(
                ("publicado", "Publicado", 100),
                ("titulo", "Título", 560),
                ("fonte", "Fonte", 150),
                ("sugestao", "Data sugerida", 110),
                ("status", "Status", 100),
            ),
            altura=16,
        )
        self.tree_not.tag_configure("novo", background="#e3f0ff")
        self.tree_not.tag_configure("confirmado", background="#e3ffe3")
        self.tree_not.tag_configure("descartado", background="#eeeeee")
        self.tree_not.bind("<Double-1>", lambda _e: self.confirmar_noticia())

    def _criar_tree(self, parent, colunas, altura=16) -> ttk.Treeview:
        moldura = ttk.Frame(parent)
        moldura.pack(fill="both", expand=True)
        ids = [c[0] for c in colunas]
        tree = ttk.Treeview(moldura, columns=ids, show="headings", height=altura)
        for cid, titulo, largura in colunas:
            tree.heading(cid, text=titulo)
            tree.column(cid, width=largura, anchor="w", stretch=(cid in ("evento", "titulo", "fonte")))
        scroll = ttk.Scrollbar(moldura, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    def _montar_rodape(self) -> None:
        self.status = tk.StringVar(value="Carregando…")
        ttk.Label(
            self, textvariable=self.status, anchor="w", padding=(10, 4)
        ).pack(fill="x", side="bottom")

    # --------------------------------------------------------------- dados
    def _carregar(self) -> None:
        hoje = dt.date.today()
        eventos: list[dict] = []
        for ano in (hoje.year, hoje.year + 1):
            try:
                eventos.extend(
                    feriados.coletar_eventos(ano, atualizar=False)
                )
            except Exception:
                pass
        # dedup
        vistos, unicos = set(), []
        for ev in sorted(eventos, key=lambda x: (x["data"], x["nome"])):
            chave = (ev["data"], ev["nome"])
            if chave not in vistos:
                vistos.add(chave)
                unicos.append(ev)
        self.eventos = unicos
        self.noticias = fontes.carregar_noticias()

    def atualizar_telas(self) -> None:
        self._carregar()
        hoje = dt.date.today()

        self.tree_prox.delete(*self.tree_prox.get_children())
        for ev in feriados.proximos_eventos(self.eventos, dias=60, base=hoje):
            tag = "pf" if ev["tipo"] == "ponto_facultativo" else "feriado"
            self.tree_prox.insert(
                "", "end",
                values=(ev["data_br"], ev["dia_semana"], ev["nome"], ev["tipo"], ev["fonte"]),
                tags=(tag,),
            )

        self.tree_pf.delete(*self.tree_pf.get_children())
        for ev in self.eventos:
            if ev["tipo"] != "ponto_facultativo":
                continue
            d = dt.date.fromisoformat(ev["data"])
            self.tree_pf.insert(
                "", "end",
                values=(d.strftime("%d/%m/%Y"), feriados.DIAS_SEMANA[d.weekday()], ev["nome"], ev["fonte"]),
                tags=("pf",),
            )

        self.tree_not.delete(*self.tree_not.get_children())
        for n in self.noticias:
            self.tree_not.insert(
                "", "end",
                values=(
                    n.get("publicado") or "—",
                    n.get("titulo") or "",
                    n.get("fonte") or "",
                    n.get("sugestao_data") or "—",
                    n.get("status") or "novo",
                ),
                tags=(n.get("status") or "novo",),
                iid=n.get("id"),
            )

        hoje_br = hoje.strftime("%d/%m/%Y")
        proximo_pf = next(
            (e for e in feriados.proximos_eventos(self.eventos, dias=120, base=hoje)
             if e["tipo"] == "ponto_facultativo"),
            None,
        )
        extra = (
            f"  |  Próximo ponto facultativo: {proximo_pf['data_br']} ({proximo_pf['nome']})"
            if proximo_pf else "  |  Nenhum ponto facultativo confirmado à frente"
        )
        self.status.set(f"Hoje: {hoje_br}  |  {len(self.eventos)} evento(s) no calendário{extra}")

    # ------------------------------------------------------------- ações
    def _rodar_em_thread(self, func, descricao: str) -> None:
        if self._ocupado:
            return
        self._ocupado = True
        self.status.set(f"{descricao}…")

        def tarefa():
            try:
                func()
                self.after(0, lambda: self._fim_thread(None))
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda e=exc: self._fim_thread(e))

        threading.Thread(target=tarefa, daemon=True).start()

    def _fim_thread(self, erro: Exception | None) -> None:
        self._ocupado = False
        if erro:
            messagebox.showerror("Erro", str(erro))
        self.atualizar_telas()

    def atualizar_agora(self) -> None:
        def trabalho():
            verificar_semanal.executar(notificar=False, atualizar=True)

        self._rodar_em_thread(trabalho, "Atualizando feriados e notícias")
        self.status.set("Atualizando feriados e notícias…")

    def agendar(self) -> None:
        ok, msg = _executar_ps1("instalar")
        if ok:
            messagebox.showinfo(
                "Agendamento",
                "Verificação semanal agendada no Windows.\nPadrão: toda segunda-feira, 08:00.\n\n" + msg,
            )
        else:
            messagebox.showerror("Agendamento", "Não foi possível agendar:\n\n" + msg)

    def remover_agendamento(self) -> None:
        if not messagebox.askyesno(
            "Remover agendamento", "Remover a verificação semanal do Agendador de Tarefas?"
        ):
            return
        ok, msg = _executar_ps1("remover")
        if ok:
            messagebox.showinfo("Agendamento", "Agendamento removido.\n\n" + msg)
        else:
            messagebox.showerror("Agendamento", "Não foi possível remover:\n\n" + msg)

    def abrir_relatorios(self) -> None:
        pasta = feriados.DADOS / "relatorios"
        pasta.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(pasta)  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showerror("Relatórios", str(exc))

    # --------------------------------------------------------- PF manual
    def adicionar_pf(self) -> None:
        data = self._pedir_data("Adicionar ponto facultativo", "")
        if not data:
            return
        nome = simpledialog.askstring(
            "Ponto facultativo", "Descrição (ex.: Decreto estadual — carnaval):"
        )
        if not nome:
            return
        feriados.adicionar_ponto_facultativo(data, nome, fonte="manual")
        self.atualizar_telas()

    def remover_pf(self) -> None:
        sel = self.tree_pf.selection()
        if not sel:
            return
        valores = self.tree_pf.item(sel[0], "values")
        data_br, _dia, nome, _fonte = valores
        data = dt.datetime.strptime(data_br, "%d/%m/%Y").date().isoformat()
        if not messagebox.askyesno("Remover", f"Remover o ponto facultativo de {data_br}?\n\n{nome}"):
            return
        feriados.remover_ponto_facultativo(data, nome)
        self.atualizar_telas()

    # -------------------------------------------------------- notícias
    def confirmar_noticia(self) -> None:
        sel = self.tree_not.selection()
        if not sel:
            return
        nid = sel[0]
        noticia = next((n for n in self.noticias if n.get("id") == nid), None)
        if not noticia:
            return
        padrao = noticia.get("sugestao_data") or ""
        data = self._pedir_data("Confirmar ponto facultativo", padrao)
        if not data:
            return
        nome = simpledialog.askstring(
            "Ponto facultativo",
            "Descrição do ponto facultativo:",
            initialvalue=noticia.get("titulo", "")[:80],
        )
        if not nome:
            return
        feriados.adicionar_ponto_facultativo(
            data, nome, fonte=noticia.get("link") or "notícia"
        )
        fontes.marcar_status(nid, "confirmado")
        self.atualizar_telas()

    def descartar_noticia(self) -> None:
        sel = self.tree_not.selection()
        if not sel:
            return
        fontes.marcar_status(sel[0], "descartado")
        self.atualizar_telas()

    # ----------------------------------------------------------- helpers
    def _pedir_data(self, titulo: str, padrao: str) -> str | None:
        texto = simpledialog.askstring(
            titulo,
            "Data do ponto facultativo (AAAA-MM-DD):",
            initialvalue=padrao or dt.date.today().isoformat(),
        )
        if not texto:
            return None
        try:
            return dt.date.fromisoformat(texto.strip()).isoformat()
        except ValueError:
            messagebox.showerror("Data inválida", "Use o formato AAAA-MM-DD, por exemplo 2026-12-08.")
            return None


def main() -> int:
    try:
        app = Painel()
    except Exception as exc:  # noqa: BLE001
        print("Falha ao abrir o painel:", exc)
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
