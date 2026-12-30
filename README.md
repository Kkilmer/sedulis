# Sedulis

Painel local para consultar o calendário de feriados e pontos facultativos da Paraíba, configurar a rotina diária e acompanhar os registros do sistema SEDULIS/SAP.

## Requisitos

- Windows 10 ou 11 para agendar e executar o registro de ponto.
- Python 3 instalado e disponível como `py` ou `python`.
- Firefox instalado para a automação do registro de ponto.

O painel web também pode abrir em outros sistemas para consulta, mas as ações que usam o Agendador de Tarefas do Windows e o Firefox dependem de Windows.

## Primeira execução

1. Extraia o ZIP para uma pasta local, por exemplo `C:\Sedulis`.
2. Execute `iniciar_ui.bat`.
3. Abra `http://127.0.0.1:8765` no navegador.
4. Em **Ponto**, informe a matrícula do próprio usuário e revise o Firefox e o perfil.
5. Em **Rotina**, confira os dias e horários antes de salvar ou ativar o agendamento automático.

Na primeira abertura, o sistema cria `config.json` com valores iniciais seguros. O modo começa como manual, o job automático fica desativado e a matrícula fica em branco. Cada usuário deve preencher sua própria configuração.

## Uso diário

Mantenha a janela do terminal aberta enquanto estiver usando o painel. Fechar essa janela encerra o servidor web. O modo automático instala uma tarefa diária no Agendador de Tarefas do Windows; o modo manual permite solicitar a criação das tarefas pelo painel.

### Conferir pontos facultativos antes de agendar

No menu **Operação → Consulta PF na web**, clique em **Consultar agora** para atualizar as notícias e fontes oficiais acompanhadas pelo sistema. A tela mostra quando a última consulta foi feita, as notícias encontradas e as datas oficiais já incluídas no calendário. Também há um atalho para pesquisar diretamente no repositório oficial do DOE-PB. Essa consulta não cria nem altera tarefas.

Para iniciar pelo terminal, execute `py ui_server.py` na pasta do projeto. Para verificar feriados e pontos facultativos manualmente:

```powershell
py verificar_semanal.py
py verificar_semanal.py --sem-notificar
py verificar_semanal.py --sem-atualizar
```

## Dados e privacidade

- `config.json` guarda as opções locais, inclusive a matrícula informada pelo usuário. Não compartilhe esse arquivo.
- Logs ficam em `dados/logs` e o perfil do Firefox em `dados/perfil_firefox`.
- Os dados públicos de feriados e pontos facultativos ficam em `dados/` e podem ser atualizados pelo sistema.
- O ZIP de distribuição não inclui configuração pessoal, logs, relatórios nem perfil do Firefox.

## Componentes

- `ui/`: interface web e seus recursos visuais.
- `ui_server.py`: servidor local e API do painel.
- `feriados.py` e `fontes.py`: calendário e fontes de feriados/notícias.
- `verificar_semanal.py`: atualização e relatório semanal.
- `rotina.py`, `agendar.ps1` e `agendador_rotina.bat`: tarefas do Windows.
- `sedulis.bat` e `sedulis_ponto.ps1`: execução do registro via Firefox.
- `historico.py`: leitura dos históricos locais.
