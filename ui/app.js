/* Sedulis — painel local (sem framework, sem build). */
(function () {
  'use strict'

  const THEMES = [
    ['default', 'Padrão', ['#f7f8fc', '#ffffff', '#5b4cf0', '#22c7d6']],
    ['dark', 'Dark clássico', ['#121212', '#23232a', '#7c5cff', '#8b72ff']],
    ['black-gray', 'Cinza e preto', ['#0f1115', '#1e232b', '#4f7cff', '#5a7fff']],
    ['pink', 'Rosa', ['#fff8fb', '#ffffff', '#e84d8a', '#f0629b']],
    ['green', 'Verde', ['#f5fbf7', '#ffffff', '#1fa463', '#27b56e']],
    ['red', 'Vermelho', ['#fff7f7', '#ffffff', '#d94141', '#e15353']],
    ['green-black', 'Verde Black', ['#0f1411', '#19221d', '#25bd70', '#33d781']],
    ['pink-black', 'Rosa Black', ['#140f13', '#241923', '#f05a9d', '#ff78b4']],
    ['red-black', 'Vermelho Black', ['#150e0e', '#251818', '#f05b5b', '#ff7777']],
    ['default-strong', 'Padrão Forte', ['#f7f8fc', '#5b4cf0', '#7669f5', '#ffffff']],
    ['green-strong', 'Verde Forte', ['#f5fbf7', '#188a53', '#35b873', '#ffffff']],
    ['pink-strong', 'Rosa Forte', ['#fff8fb', '#d93e7c', '#ee6a9d', '#ffffff']],
    ['red-strong', 'Vermelho Forte', ['#fff7f7', '#c83232', '#e85c5c', '#ffffff']],
  ]

  const TEMA_KEY = 'konnix-sedulis-tema'
  const SIDEBAR_KEY = 'konnix-sedulis-sidebar'
  const MESES = [
    'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
    'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro',
  ]
  const DIAS_CAL = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb']
  const DIAS = [
    ['MON', 'Seg'], ['TUE', 'Ter'], ['WED', 'Qua'], ['THU', 'Qui'],
    ['FRI', 'Sex'], ['SAT', 'Sáb'], ['SUN', 'Dom'],
  ]
  const PAGE_TITLES = {
    overview: 'Visão geral',
    calendario: 'Calendário',
    rotina: 'Rotina',
    ponto: 'Ponto',
    config: 'Configurações',
    consulta: 'Consulta na web',
  }

  const agora = new Date()
  const state = {
    page: 'overview',
    cfg: null,
    hoje: null,
    eventos: [],
    status: null,
    historico: null,
    consultaPF: null,
    historicoPaginas: {
      ponto: { pagina: 0, tamanho: 5 },
      rotina: { pagina: 0, tamanho: 5 },
      verificacoes: { pagina: 0, tamanho: 5 },
    },
    sistema: null,
    msg: null,
    dryrun: null,
    busy: false,
    tema: 'default',
    sidebarRecolhida: false,
    eventosAno: {},
    carregandoAno: {},
    calAno: agora.getFullYear(),
    calMes: agora.getMonth() + 1,
  }

  const $ = (sel, root) => (root || document).querySelector(sel)
  const $$ = (sel, root) => Array.prototype.slice.call((root || document).querySelectorAll(sel))

  // ----------------------------------------------------------------- utils
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    })
  }

  function dois(n) {
    return String(n).padStart(2, '0')
  }

  function dataBR(iso) {
    if (!iso) return '—'
    const partes = String(iso).split('-')
    if (partes.length !== 3) return String(iso)
    return partes[2] + '/' + partes[1] + '/' + partes[0]
  }

  function dataHojeISO() {
    if (state.hoje && state.hoje.data) return state.hoje.data
    const d = new Date()
    return d.getFullYear() + '-' + dois(d.getMonth() + 1) + '-' + dois(d.getDate())
  }

  function getPath(obj, path) {
    return path.split('.').reduce(function (o, k) {
      return o == null ? undefined : o[k]
    }, obj)
  }

  function setPath(obj, path, value) {
    const chaves = path.split('.')
    let atual = obj
    for (let i = 0; i < chaves.length - 1; i++) {
      const k = chaves[i]
      if (atual[k] == null) atual[k] = /^\d+$/.test(chaves[i + 1]) ? [] : {}
      atual = atual[k]
    }
    atual[chaves[chaves.length - 1]] = value
  }

  function windowsDisponivel() {
    return state.sistema ? !!state.sistema.windows : true
  }

  async function api(path, opts) {
    const config = Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {})
    const resp = await fetch(path, config)
    const texto = await resp.text()
    let dados = null
    try { dados = texto ? JSON.parse(texto) : null } catch (_) { dados = null }
    if (!resp.ok) {
      const msg = (dados && (dados.error || dados.stderr || dados.detail)) || texto || ('HTTP ' + resp.status)
      throw new Error(String(msg).slice(0, 600))
    }
    return dados
  }

  // ---------------------------------------------------------------- temas
  function normalizarTema(tema) {
    const t = String(tema || '').trim().toLowerCase().replace(/_/g, '-')
    return THEMES.some(function (o) { return o[0] === t }) ? t : 'default'
  }

  function lerTema() {
    try { return normalizarTema(localStorage.getItem(TEMA_KEY)) } catch (_) { return 'default' }
  }

  function temaEscuro(tema) {
    return tema === 'dark' || tema === 'black-gray' || tema.slice(-6) === '-black'
  }

  function aplicarTema(tema) {
    const t = normalizarTema(tema)
    state.tema = t
    if (t === 'default') delete document.documentElement.dataset.theme
    else document.documentElement.dataset.theme = t
    try { localStorage.setItem(TEMA_KEY, t) } catch (_) { /* sem storage */ }
    marcarTemas()
  }

  function marcarTemas() {
    $$('[data-tema]').forEach(function (botao) {
      const ativo = botao.dataset.tema === state.tema
      botao.classList.toggle('selected', ativo)
      botao.setAttribute('aria-checked', ativo ? 'true' : 'false')
    })
  }

  function markupTemas() {
    return THEMES.map(function (tema) {
      const id = tema[0], label = tema[1], cores = tema[2]
      return '<button type="button" class="kx-theme-option" data-tema="' + id + '" role="radio" aria-checked="false" aria-label="' + esc(label) + '">' +
        '<span class="kx-theme-option-label">' + esc(label) + '</span>' +
        '<span class="kx-theme-swatches">' + cores.map(function (cor) {
          return '<i style="background:' + cor + '"></i>'
        }).join('') + '</span></button>'
    }).join('')
  }

  function abrirTema() {
    const back = $('#theme-backdrop')
    if (back) back.classList.add('open')
  }

  function fecharTema() {
    const back = $('#theme-backdrop')
    if (back) back.classList.remove('open')
  }

  function fecharDryRun() {
    const back = $('#dryrun-backdrop')
    if (back) back.classList.remove('open')
    const origem = $('#btn-dryrun')
    if (origem) origem.focus()
  }

  function resultadoDryRun(resultado, erro) {
    const bruto = String(erro || (resultado && (resultado.stderr || resultado.stdout || resultado.error)) || '')
    const achar = function (rotulo) {
      const match = bruto.match(new RegExp('(?:^|\\n)\\s*(?:\\[[^\\]]+\\]\\s*(?:INFO|OK|WARN|ERROR)\\s*)?' + rotulo + ':\\s*(.+)', 'i'))
      return match ? match[1].trim() : ''
    }
    const sucesso = !erro && !!(resultado && resultado.ok)
    return {
      sucesso: sucesso,
      titulo: 'Relatório de retorno do DryRun',
      mensagem: sucesso
        ? 'A página do SAP foi validada com sucesso. Nenhum ponto foi registrado durante este teste.'
        : 'O teste não foi concluído. Verifique o motivo e o arquivo de log abaixo antes de tentar novamente.',
      motivo: sucesso ? '' : String(erro || achar('Resultado') || resultado && resultado.error || 'Falha sem detalhe retornado.').slice(0, 400),
      resultado: achar('Resultado') || (sucesso ? 'SUCESSO' : 'FALHA'),
      ponto: achar('Ponto'),
      pagina: achar('Pagina'),
      navegador: achar('Navegador') || (bruto.match(/Navegador fechado:\s*(True|False)/i) || [])[1] || '',
      log: achar('Log'),
    }
  }

  function abrirDryRun(resultado) {
    state.dryrun = resultado
    const back = $('#dryrun-backdrop')
    if (!back) return
    $('#dryrun-title').textContent = resultado.titulo
    $('#dryrun-status').textContent = resultado.sucesso ? 'SUCESSO' : 'FALHA'
    $('#dryrun-status').className = 'ks-result-badge ' + (resultado.sucesso ? 'is-ok' : 'is-error')
    $('#dryrun-message').textContent = resultado.mensagem
    const motivo = $('#dryrun-reason')
    motivo.textContent = resultado.motivo
    motivo.hidden = !resultado.motivo
    $('#dryrun-time').textContent = new Date().toLocaleString('pt-BR')
    const detalhes = [
      ['Resultado', resultado.resultado], ['Matrícula', resultado.ponto],
      ['Página verificada', resultado.pagina], ['Navegador', resultado.navegador],
      ['Arquivo de log', resultado.log],
    ].filter(function (item) { return item[1] })
    $('#dryrun-details').innerHTML = detalhes.map(function (item) {
      return '<div class="ks-result-row"><span>' + esc(item[0]) + '</span><strong>' + esc(item[1]) + '</strong></div>'
    }).join('')
    back.classList.add('open')
    $('#dryrun-close').focus()
  }

  async function executarDryRun() {
    if (state.busy) return
    state.busy = true
    state.msg = null
    render()
    let resultado, erro
    try {
      resultado = await api('/api/ponto/dryrun', { method: 'POST', body: '{}' })
    } catch (e) {
      erro = e.message || String(e)
    }
    try { await buscarDados() } catch (_) { /* mantém o resultado principal do DryRun */ }
    state.busy = false
    render()
    abrirDryRun(resultadoDryRun(resultado, erro))
  }

  // -------------------------------------------------------------- sidebar
  function lerSidebar() {
    try { return localStorage.getItem(SIDEBAR_KEY) === '1' } catch (_) { return false }
  }

  function aplicarSidebar(recolhida) {
    state.sidebarRecolhida = !!recolhida
    const app = $('.kx-app')
    if (app) app.classList.toggle('ks-collapsed', state.sidebarRecolhida)
    const botao = $('#btn-sidebar')
    if (botao) {
      botao.setAttribute('aria-expanded', state.sidebarRecolhida ? 'false' : 'true')
      botao.title = state.sidebarRecolhida ? 'Expandir menu' : 'Recolher menu'
    }
    try { localStorage.setItem(SIDEBAR_KEY, state.sidebarRecolhida ? '1' : '0') } catch (_) { /* sem storage */ }
  }

  // -------------------------------------------------------------- navegação
  const NAV = [
    {
      label: 'Operação',
      itens: [
        { page: 'overview', icon: '▦', texto: 'Visão geral' },
        { page: 'calendario', icon: '▤', texto: 'Calendário' },
        { page: 'consulta', icon: '⌕', texto: 'Consulta PF na web' },
        { page: 'rotina', icon: '◈', texto: 'Rotina' },
        { page: 'ponto', icon: '↪', texto: 'Ponto' },
      ],
    },
    {
      label: 'Sistema',
      itens: [{ page: 'config', icon: '⚙', texto: 'Configurações' }],
    },
  ]

  function renderNav() {
    const html = NAV.map(function (grupo) {
      return '<span class="kx-nav-label">' + esc(grupo.label) + '</span>' +
        grupo.itens.map(function (item) {
          const ativo = state.page === item.page ? ' active' : ''
          return '<a href="#' + item.page + '" data-page="' + item.page + '" title="' + esc(item.texto) + '" class="' + ativo.trim() + '">' +
            '<span class="kx-nav-icon">' + item.icon + '</span><span class="kx-nav-text">' + esc(item.texto) + '</span></a>'
        }).join('')
    }).join('')
    const nav = $('#nav')
    if (nav) nav.innerHTML = html
  }

  function irPara(page) {
    if (!PAGE_TITLES[page]) page = 'overview'
    state.page = page
    state.msg = null
    try { history.replaceState(null, '', '#' + page) } catch (_) { /* hash indisponível */ }
    render()
    window.scrollTo(0, 0)
  }

  // --------------------------------------------------------------- pedaços
  function alerta() {
    if (!state.msg) return ''
    const tipos = {
      ok: { cls: 'kx-alert-ok', titulo: 'Tudo certo' },
      warn: { cls: 'kx-alert-info', titulo: 'Atenção' },
      info: { cls: 'kx-alert-info', titulo: 'Disponível no Windows' },
      err: { cls: 'kx-alert-danger', titulo: 'Não foi possível' },
    }
    const tipo = tipos[state.msg.type] || tipos.err
    return '<div class="kx-alert ' + tipo.cls + '" style="margin-bottom:16px"><div><strong>' + tipo.titulo + '</strong><p>' + esc(state.msg.text) + '</p></div></div>'
  }

  function notaWindows() {
    if (windowsDisponivel()) return ''
    return '<div class="kx-alert kx-alert-info" style="margin-top:12px"><div><strong>Ações do Windows indisponíveis</strong>' +
      '<p>O agendamento e o registro de ponto exigem Windows. Inicie o painel local pelo <code>iniciar_ui.bat</code>.</p></div></div>'
  }

  function stat(label, valor, detalhe, cor) {
    return '<div class="kx-card kx-stat">' +
      '<div class="kx-stat-label">' + esc(label) + '</div>' +
      '<strong class="' + (cor || '') + '">' + esc(valor) + '</strong>' +
      '<small class="kx-muted">' + esc(detalhe) + '</small>' +
      '</div>'
  }

  function tipoBadge(tipo) {
    if (tipo === 'ponto_facultativo') return '<span class="kx-badge kx-badge-warn">Ponto facultativo</span>'
    if (tipo === 'estadual') return '<span class="kx-badge kx-badge-info">Estadual</span>'
    return '<span class="kx-badge kx-badge-danger">Nacional</span>'
  }

  function tabelaEventos(lista, vazio) {
    if (!lista || !lista.length) {
      return '<p class="kx-muted" style="padding:16px;margin:0">' + esc(vazio) + '</p>'
    }
    return '<div class="kx-table-wrap"><table class="kx-table"><thead><tr>' +
      '<th>Data</th><th>Dia</th><th>Evento</th><th>Tipo</th><th>Fonte</th>' +
      '</tr></thead><tbody>' + lista.map(function (ev) {
        return '<tr>' +
          '<td>' + esc(ev.data_br || dataBR(ev.data)) + '</td>' +
          '<td>' + esc(ev.dia_semana) + '</td>' +
          '<td class="ks-wrap">' + esc(ev.nome) + '</td>' +
          '<td>' + tipoBadge(ev.tipo) + '</td>' +
      '<td class="ks-wrap kx-muted">' + (ev.link && /^https?:\/\//i.test(ev.link)
        ? '<a class="ks-source-link" href="' + esc(ev.link) + '" target="_blank" rel="noopener noreferrer">' + esc(ev.fonte || 'Abrir fonte') + ' ↗</a>'
        : esc(ev.fonte || '—')) + '</td>' +
          '</tr>'
      }).join('') + '</tbody></table></div>'
  }

  function campo(label, bind, valor, tipo) {
    const atributos = tipo === 'number' ? ' type="number" data-tipo="int"' : ''
    return '<label>' + esc(label) +
      '<input class="kx-input"' + atributos + ' data-bind="' + bind + '" value="' + esc(valor == null ? '' : valor) + '">' +
      '</label>'
  }

  function campoAjuda(label, ajuda, bind, valor, tipo) {
    const atributos = tipo === 'number' ? ' type="number" data-tipo="int"' : ''
    return '<label><span class="ks-label-help">' + esc(label) +
      '<span class="ks-help-icon" role="img" tabindex="0" title="' + esc(ajuda) + '" aria-label="Ajuda: ' + esc(ajuda) + '">?</span></span>' +
      '<input class="kx-input"' + atributos + ' data-bind="' + bind + '" value="' + esc(valor == null ? '' : valor) + '"></label>'
  }

  function check(bind, label) {
    const marcado = getPath(state.cfg, bind) ? ' checked' : ''
    return '<label class="kx-check" style="font-size:12px"><input type="checkbox" data-bind="' + bind + '"' + marcado + '> ' + esc(label) + '</label>'
  }

  // ------------------------------------------------------------- ações
  function acaoRapida(acao, icone, titulo, descricao, primaria) {
    const somenteWindows = acao === 'agendar' || acao === 'dryrun'
    const desabilitado = state.busy || (somenteWindows && !windowsDisponivel())
    const dica = somenteWindows && !windowsDisponivel() ? 'Disponível apenas no host Windows' : ''
    return '<button' + (acao === 'dryrun' ? ' id="btn-dryrun"' : '') + ' class="ks-action' + (primaria ? ' ks-action-primary' : '') + '" data-action="' + acao + '"' +
      (desabilitado ? ' disabled' : '') + (dica ? ' title="' + esc(dica) + '"' : '') + '>' +
      '<span class="ks-action-icon">' + icone + '</span>' +
      '<strong>' + esc(titulo) + '</strong>' +
      '<small>' + esc(descricao) + '</small></button>'
  }

  function botaoWindows(acao, classe, texto, extra) {
    const desabilitado = state.busy || !windowsDisponivel()
    return '<button' + (acao === 'dryrun' ? ' id="btn-dryrun"' : '') + ' class="' + classe + '" data-action="' + acao + '"' +
      (desabilitado ? ' disabled title="Disponível apenas no host Windows"' : '') + '>' + esc(texto) + '</button>' + (extra || '')
  }

  // ------------------------------------------------------------ calendário
  function garantirEventosAno(ano, atualizar) {
    if (!ano) return
    if (!atualizar && (state.eventosAno[ano] || state.carregandoAno[ano])) return
    state.carregandoAno[ano] = true
    api('/api/calendario/eventos?ano=' + ano + (atualizar ? '&atualizar=1' : ''))
      .then(function (r) {
        state.eventosAno[ano] = (r && r.eventos) || []
      })
      .catch(function (erro) {
        state.eventosAno[ano] = []
        if (!state.msg) {
          state.msg = { type: 'err', text: 'Falha ao carregar o calendário: ' + (erro.message || erro) }
        }
      })
      .then(function () {
        state.carregandoAno[ano] = false
        if (state.page === 'overview' || state.page === 'calendario') render()
      })
  }

  function eventosDoMes() {
    const lista = state.eventosAno[state.calAno]
    if (!lista) return null
    const prefixo = state.calAno + '-' + dois(state.calMes)
    return lista.filter(function (ev) { return ev.data && ev.data.slice(0, 7) === prefixo })
  }

  function markupCalendario() {
    const ano = state.calAno
    const mes = state.calMes
    const lista = state.eventosAno[ano]
    const porDia = {}
    ;(lista || []).forEach(function (ev) {
      if (ev && ev.data) {
        porDia[ev.data] = porDia[ev.data] || []
        porDia[ev.data].push(ev)
      }
    })

    const primeiro = new Date(ano, mes - 1, 1)
    const inicio = new Date(ano, mes - 1, 1 - primeiro.getDay())
    const hojeISO = dataHojeISO()
    let celulas = ''

    for (let i = 0; i < 42; i++) {
      const d = new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + i)
      const iso = d.getFullYear() + '-' + dois(d.getMonth() + 1) + '-' + dois(d.getDate())
      const evs = porDia[iso] || []
      const feriado = evs.some(function (e) { return e.tipo === 'nacional' || e.tipo === 'estadual' })
      const pf = evs.some(function (e) { return e.tipo === 'ponto_facultativo' })
      const fora = d.getMonth() !== mes - 1
      const fds = d.getDay() === 0 || d.getDay() === 6

      const classes = ['ks-cal-day']
      if (fora) classes.push('fora')
      if (fds) classes.push('fds')
      if (feriado) classes.push('feriado')
      if (pf) classes.push('pf')
      if (iso === hojeISO) classes.push('hoje')

      const titulo = evs.map(function (e) {
        return e.nome + ' (' + (e.tipo === 'ponto_facultativo' ? 'ponto facultativo' : e.tipo) + ')'
      }).join(' · ')

      const rotulos = evs.slice(0, 2).map(function (e) {
        const classe = e.tipo === 'ponto_facultativo' ? 'ev-pf' : 'ev-feriado'
        return '<span class="ev ' + classe + '">' + esc(e.nome) + '</span>'
      }).join('')

      celulas += '<div class="' + classes.join(' ') + '"' + (titulo ? ' title="' + esc(titulo) + '"' : '') + '>' +
        '<span class="dia">' + d.getDate() + '</span>' + rotulos + '</div>'
    }

    const doMes = eventosDoMes()
    const tituloMes = MESES[mes - 1].charAt(0).toLocaleUpperCase('pt-BR') + MESES[mes - 1].slice(1)
    const legenda = '<div class="kx-legend" style="margin-top:12px;flex-wrap:wrap">' +
      '<span><i class="kx-dot" style="background:var(--konnix-danger)"></i>Feriado</span>' +
      '<span><i class="kx-dot" style="background:#d9a11b"></i>Ponto facultativo</span>' +
      '<span><i class="kx-dot" style="background:var(--konnix-primary)"></i>Hoje</span>' +
      '</div>'

    const anos = []
    for (let y = ano - 5; y <= ano + 5; y++) {
      anos.push('<option value="' + y + '"' + (y === ano ? ' selected' : '') + '>' + y + '</option>')
    }
    return '<div class="ks-cal-head"><div><strong>' + esc(tituloMes) + ' de ' + ano + '</strong>' +
      '<div class="kx-muted" style="font-size:11px;margin-top:2px">' +
      (lista ? ((doMes || []).length + ' evento(s) no mês') : 'Carregando eventos…') +
      '</div></div>' +
      '<div class="ks-cal-nav" aria-label="Navegação do calendário">' +
      '<button class="kx-icon-btn" data-action="cal-prev" title="Mês anterior" aria-label="Mês anterior">‹</button>' +
      '<label class="sr-only" for="cal-mes">Mês</label><select class="kx-input ks-cal-month" id="cal-mes" data-cal-mes aria-label="Selecionar mês">' +
      MESES.map(function (nome, i) { return '<option value="' + (i + 1) + '"' + (i + 1 === mes ? ' selected' : '') + '>' + esc(nome.charAt(0).toLocaleUpperCase('pt-BR') + nome.slice(1)) + '</option>' }).join('') +
      '</select><label class="sr-only" for="cal-ano">Ano</label><select class="kx-input ks-cal-year" id="cal-ano" data-cal-ano aria-label="Selecionar ano">' + anos.join('') + '</select>' +
      '<button class="kx-button kx-button-secondary" data-action="cal-hoje">Ir para hoje</button>' +
      '<button class="kx-icon-btn" data-action="cal-next" title="Próximo mês" aria-label="Próximo mês">›</button>' +
      '</div></div>' +
      '<div class="ks-cal">' +
      DIAS_CAL.map(function (dia) { return '<div class="ks-cal-dow">' + dia + '</div>' }).join('') +
      celulas + '</div>' + legenda
  }

  function avancarMes(delta) {
    let mes = state.calMes + delta
    let ano = state.calAno
    while (mes < 1) { mes += 12; ano -= 1 }
    while (mes > 12) { mes -= 12; ano += 1 }
    state.calMes = mes
    state.calAno = ano
    render()
    garantirEventosAno(ano)
  }

  function irMesAtual() {
    const d = new Date()
    state.calAno = d.getFullYear()
    state.calMes = d.getMonth() + 1
    render()
    garantirEventosAno(state.calAno)
  }

  // ------------------------------------------------------------- históricos
  function vazioTabela(texto) {
    return '<p class="kx-muted" style="padding:16px;margin:0">' + esc(texto) + '</p>'
  }

  function itensHistorico(tipo, lista) {
    const pag = state.historicoPaginas[tipo]
    const totalPaginas = Math.max(1, Math.ceil(lista.length / pag.tamanho))
    pag.pagina = Math.min(pag.pagina, totalPaginas - 1)
    return lista.slice(pag.pagina * pag.tamanho, (pag.pagina + 1) * pag.tamanho)
  }

  function controlesHistorico(tipo, lista) {
    const pag = state.historicoPaginas[tipo]
    const totalPaginas = Math.max(1, Math.ceil(lista.length / pag.tamanho))
    pag.pagina = Math.min(pag.pagina, totalPaginas - 1)
    return '<div class="ks-history-pages" aria-label="Paginação do histórico">' +
      '<label>Registros por página <select class="kx-input" data-historico-tamanho="' + tipo + '">' +
      [5, 10, 15].map(function (n) { return '<option value="' + n + '"' + (pag.tamanho === n ? ' selected' : '') + '>' + n + '</option>' }).join('') +
      '</select></label>' +
      '<nav aria-label="Navegar pelas páginas do histórico">' +
      '<button class="kx-button kx-button-secondary" data-action="historico-anterior" data-tipo-historico="' + tipo + '"' + (pag.pagina <= 0 ? ' disabled' : '') + '>‹ Voltar</button>' +
      '<span class="ks-history-page-label">Página ' + (pag.pagina + 1) + ' de ' + totalPaginas + '</span>' +
      '<button class="kx-button kx-button-secondary" data-action="historico-proxima" data-tipo-historico="' + tipo + '"' + (pag.pagina + 1 >= totalPaginas ? ' disabled' : '') + '>Avançar ›</button></nav></div>'
  }

  function rotuloPonto(resultado) {
    if (resultado === 'sucesso') return 'Registrado'
    if (resultado === 'falha') return 'Falha'
    if (resultado === 'dryrun') return 'DryRun'
    return resultado || '—'
  }

  function badgePonto(resultado) {
    if (resultado === 'sucesso') return 'kx-badge-ok'
    if (resultado === 'falha') return 'kx-badge-danger'
    return 'kx-badge-info'
  }

  function rotuloRotina(status) {
    if (status === 'agendado') return 'Agendado'
    if (status === 'pulado') return 'Pulado'
    if (status === 'desabilitado') return 'Desabilitado'
    if (status === 'erro') return 'Erro'
    return 'Concluído'
  }

  function badgeRotina(status) {
    if (status === 'agendado') return 'kx-badge-ok'
    if (status === 'erro') return 'kx-badge-danger'
    if (status === 'pulado' || status === 'desabilitado') return 'kx-badge-warn'
    return 'kx-badge-info'
  }

  function tabelaPonto() {
    const lista = (state.historico && state.historico.ponto) || []
    if (!lista.length) return vazioTabela('Nenhum registro de ponto encontrado nos logs.')
    return '<div class="kx-table-wrap"><table class="kx-table"><thead><tr>' +
      '<th>Dia</th><th>Data</th><th>Hora</th><th>Resultado</th><th>Detalhe</th>' +
      '</tr></thead><tbody>' + itensHistorico('ponto', lista).map(function (e) {
        return '<tr>' +
          '<td>' + esc(e.dia_semana) + '</td>' +
          '<td>' + esc(e.data_br) + '</td>' +
          '<td>' + esc(e.hora) + '</td>' +
          '<td><span class="kx-badge ' + badgePonto(e.resultado) + '">' + esc(rotuloPonto(e.resultado)) + '</span></td>' +
          '<td class="ks-wrap kx-muted">' + esc(e.detalhe || '—') + '</td>' +
          '</tr>'
      }).join('') + '</tbody></table></div>'
  }

  function tabelaRotina() {
    const lista = (state.historico && state.historico.rotina) || []
    if (!lista.length) return vazioTabela('Nenhuma execução da rotina encontrada nos logs.')
    return '<div class="kx-table-wrap"><table class="kx-table"><thead><tr>' +
      '<th>Dia</th><th>Data</th><th>Hora</th><th>Situação</th><th>Detalhe</th>' +
      '</tr></thead><tbody>' + itensHistorico('rotina', lista).map(function (e) {
        return '<tr>' +
          '<td>' + esc(e.dia_semana) + '</td>' +
          '<td>' + esc(e.data_br) + '</td>' +
          '<td>' + esc(e.hora) + '</td>' +
          '<td><span class="kx-badge ' + badgeRotina(e.status) + '">' + esc(rotuloRotina(e.status)) + '</span></td>' +
          '<td class="ks-wrap kx-muted">' + esc(e.detalhe || '—') + '</td>' +
          '</tr>'
      }).join('') + '</tbody></table></div>'
  }

  function tabelaVerificacoes() {
    const lista = (state.historico && state.historico.verificacoes) || []
    if (!lista.length) return vazioTabela('Nenhuma busca semanal encontrada nos logs.')
    return '<div class="kx-table-wrap"><table class="kx-table"><thead><tr>' +
      '<th>Dia</th><th>Data</th><th>Hora</th><th>Eventos</th><th>Pontos facultativos</th><th>Notícias novas</th><th>Resultado</th>' +
      '</tr></thead><tbody>' + itensHistorico('verificacoes', lista).map(function (e) {
        let resultado
        if (e.erro) resultado = '<span class="kx-badge kx-badge-danger">Erro</span>'
        else if (e.encontrou) resultado = '<span class="kx-badge kx-badge-ok">Encontrou PF</span>'
        else resultado = '<span class="kx-badge kx-badge-warn">Nenhum PF</span>'
        return '<tr>' +
          '<td>' + esc(e.dia_semana) + '</td>' +
          '<td>' + esc(e.data_br) + '</td>' +
          '<td>' + esc(e.hora) + '</td>' +
          '<td>' + esc(e.eventos == null ? '—' : e.eventos) + '</td>' +
          '<td>' + esc(e.pontos_facultativos == null ? '—' : e.pontos_facultativos) + '</td>' +
          '<td>' + esc(e.noticias_novas == null ? '—' : e.noticias_novas) + '</td>' +
          '<td>' + resultado + '</td>' +
          '</tr>'
      }).join('') + '</tbody></table></div>'
  }

  function cardStatus() {
    const tarefas = (state.status && state.status.tarefas) || []
    const tarefasInfo = (state.status && state.status.tarefas_info) || []
    const previa = (state.status && state.status.previa) || null
    const programa = (state.status && state.status.programa) || (state.cfg && state.cfg.rotina && state.cfg.rotina.programa) || '—'
    const itens = windowsDisponivel()
      ? tarefasInfo.map(function (t) {
        return t.nome + ' · próxima execução: ' + (t.proxima || 'não informada') + ' · ' + (t.status || 'pronta')
      })
      : (previa && previa.janelas ? previa.janelas.filter(function (j) { return j.habilitada !== false }).map(function (j) { return j.tarefa + ' | previsão: ' + j.hora_prevista }) : [])
    const descricaoLista = windowsDisponivel()
      ? (itens.length ? itens.join('\n') : ((state.status && state.status.observacao) || '(nenhuma tarefa de hoje encontrada)'))
      : (previa ? previa.situacao + '\n' + (itens.length ? itens.join('\n') : '(nenhuma janela habilitada)') : '(prévia indisponível)')
    const jobConsultado = !!state.status
    const jobAtivo = !!(state.status && state.status.automatico_ativo)
    const jobNome = (state.status && state.status.automatico_nome) || '—'
    const jobHora = (state.status && state.status.automatico_hora) || '06:00'
    return '<div class="kx-card" style="margin-top:16px">' +
      '<div class="kx-card-head"><div><h2>Status do agendamento</h2><p>' + (windowsDisponivel() ? 'Tarefas reais do Agendador do Windows.' : 'Prévia do que seria criado no host Windows; nenhuma tarefa foi criada.') + '</p></div>' +
      '<div class="ks-actions">' +
      botaoWindows('agendar', 'kx-button kx-button-secondary', 'Criar horários de hoje (manual)') +
      '<button class="kx-button kx-button-secondary" data-action="status">Ver status</button>' +
      '</div></div>' +
      '<div class="kx-card-body">' +
      '<div class="ks-scheduler-status"><span class="kx-muted">Job automático</span><strong class="kx-badge ' + (jobAtivo ? 'kx-badge-ok' : 'kx-badge-warn') + '">' + (jobAtivo ? 'Ativo' : (jobConsultado ? 'Desativado' : 'Consultando…')) + '</strong><span class="kx-muted">' + esc(jobNome) + ' · diariamente às ' + esc(jobHora) + '</span></div>' +
      '<div class="ks-program-info"><span>Aplicativo configurado para executar o registro de ponto</span><code title="' + esc(programa) + '">' + esc(programa) + '</code></div>' +
      '<pre class="kx-code ks-pre">' + esc(descricaoLista) + '</pre>' +
      agendaSemanaMarkup() +
      '<p class="kx-form-hint" style="margin-top:10px">Para criar tarefas ou registrar ponto, execute o painel localmente no Windows pelo iniciar_ui.bat.</p>' +
      '</div></div>'
  }

  function agendaSemanaMarkup() {
    const registros = (state.historico && state.historico.rotina) || []
    const hoje = new Date()
    hoje.setHours(0, 0, 0, 0)
    const inicio = new Date(hoje)
    inicio.setDate(inicio.getDate() - ((inicio.getDay() + 6) % 7))
    const fim = new Date(inicio)
    fim.setDate(fim.getDate() + 7)
    const semana = registros.filter(function (registro) {
      const pedacos = String(registro.quando || '').slice(0, 10).split('-').map(Number)
      if (pedacos.length !== 3 || !pedacos[0]) return false
      const data = new Date(pedacos[0], pedacos[1] - 1, pedacos[2])
      return data >= inicio && data < fim
    })
    if (!semana.length) {
      return '<div class="ks-week-schedule"><h3>Agendamentos desta semana</h3><p class="kx-form-hint">Ainda não há execuções do agendador registradas nesta semana.</p></div>'
    }
    return '<div class="ks-week-schedule"><h3>Agendamentos desta semana</h3><div class="kx-table-wrap"><table class="kx-table"><thead><tr><th>Dia</th><th>Data</th><th>Resultado</th><th>Horários criados ou motivo</th></tr></thead><tbody>' +
      semana.map(function (registro) {
        return '<tr><td>' + esc(registro.dia_semana) + '</td><td>' + esc(registro.data_br) + '</td>' +
          '<td><span class="kx-badge ' + badgeRotina(registro.status) + '">' + esc(rotuloRotina(registro.status)) + '</span></td>' +
          '<td class="ks-wrap kx-muted">' + esc(registro.detalhe || '—') + '</td></tr>'
      }).join('') + '</tbody></table></div></div>'
  }

  function itemResumo(rotulo, valor, detalhe) {
    return '<div class="ks-resumo-item"><span class="kx-dot"></span><p><strong>' + esc(rotulo) + '</strong>' +
      '<small>' + esc(valor) + (detalhe ? ' · ' + esc(detalhe) : '') + '</small></p></div>'
  }

  // ---------------------------------------------------------------- páginas
  function carregando() {
    return '<div class="kx-page-heading"><div><p class="kx-kicker">Sedulis</p><h1>Carregando…</h1>' +
      '<p>Lendo configuração, calendário e tarefas.</p></div></div>' +
      alerta() +
      '<div class="kx-card"><div class="kx-card-body"><p class="kx-muted" style="margin:0">Aguarde enquanto o painel carrega os dados locais.</p></div></div>'
  }

  function paginaOverview() {
    const hoje = state.hoje || {}
    const eventos = state.eventos || []
    const prox = eventos.find(function (ev) { return ev.tipo === 'ponto_facultativo' })
    const tarefas = (state.status && state.status.tarefas) || []
    const detalheHoje = !hoje.data ? 'Carregando…'
      : hoje.dia_reposicao ? 'Reposição por feriado/ponto facultativo'
      : !hoje.dia_configurado ? 'Dia não configurado'
        : hoje.bloqueado ? 'Bloqueado: ' + (hoje.motivo || 'calendário')
          : 'Rotina liberada'
    const prefixo = (state.cfg && state.cfg.rotina && state.cfg.rotina.prefixo_tarefa) || '—'
    const programa = (state.status && state.status.programa) || (state.cfg && state.cfg.rotina && state.cfg.rotina.programa) || '—'
    const ultimo = state.historico && state.historico.ponto && state.historico.ponto[0]
    const ultimaBusca = state.historico && state.historico.verificacoes && state.historico.verificacoes[0]
    const doMes = eventosDoMes()

    const ultimoTexto = ultimo
      ? ultimo.data_br + ' ' + ultimo.hora
      : 'Sem registro no histórico'
    const ultimoDetalhe = ultimo ? rotuloPonto(ultimo.resultado) : ''

    const buscaTexto = ultimaBusca
      ? ultimaBusca.data_br + ' ' + ultimaBusca.hora
      : 'Sem busca registrada'
    const buscaDetalhe = ultimaBusca
      ? (ultimaBusca.erro ? 'erro' : (ultimaBusca.encontrou ? 'encontrou PF' : 'nenhum PF'))
      : ''

    return '<div class="kx-page-heading"><div><p class="kx-kicker">Monitoramento</p><h1>Visão geral</h1>' +
      '<p>Calendário da Paraíba, ponto e agendamento em um só painel.</p></div>' +
      '<button class="kx-button kx-button-primary" data-action="recarregar">↻ Recarregar</button></div>' +
      alerta() +
      '<div class="kx-grid kx-grid-4">' +
      stat('Hoje', hoje.data ? dataBR(hoje.data) : '—', detalheHoje, hoje.bloqueado ? 'kx-danger' : 'kx-positive') +
      stat('Próximo ponto facultativo', prox ? prox.data_br : '—', prox ? prox.nome : 'Nenhum confirmado em 60 dias', prox ? 'kx-warning' : '') +
      stat('Eventos no calendário', eventos.length, 'Feriados e pontos facultativos (60 dias)') +
      stat('Tarefas agendadas', state.status ? tarefas.length : '—', windowsDisponivel() ? 'Tarefas do prefixo no Windows' : 'Disponível no host Windows') +
      '</div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Calendário do mês</h2>' +
      '<p>Feriados e pontos facultativos marcados nas datas.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + (doMes ? doMes.length + ' no mês' : 'Carregando…') + '</span></div>' +
      '<div class="kx-card-body">' + markupCalendario() + '</div></div>' +
      '<div class="kx-grid kx-grid-2" style="margin-top:16px">' +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Ações rápidas</h2><p>Atalhos para a operação do dia.</p></div></div>' +
      '<div class="kx-card-body"><div class="ks-quick">' +
      acaoRapida('agendar', '⏱', 'Agendar hoje manualmente', 'Monta agora os horários de hoje no Windows.', true) +
      acaoRapida('status', '📋', 'Ver status', 'Lista as tarefas do prefixo configurado.') +
      acaoRapida('dryrun', '🧪', 'Testar ponto (DryRun)', 'Abre o Firefox e valida a página sem registrar.') +
      acaoRapida('ir-rotina', '⚙', 'Configurar rotina', 'Dias, janelas e programa de execução.') +
      '</div>' + notaWindows() + '</div></div>' +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Resumo operacional</h2><p>Situação atual da automação.</p></div></div>' +
      '<div class="kx-card-body"><div class="ks-resumo">' +
      itemResumo('Hoje', hoje.data ? dataBR(hoje.data) : '—', detalheHoje) +
      itemResumo('Programa', programa) +
      itemResumo('Prefixo das tarefas', prefixo) +
      itemResumo('Último ponto', ultimoTexto, ultimoDetalhe) +
      itemResumo('Última busca semanal', buscaTexto, buscaDetalhe) +
      '</div></div></div></div>'
  }

  function paginaCalendario() {
    const eventos = state.eventos || []
    const doMes = eventosDoMes()
    const pfs = (doMes || []).filter(function (ev) { return ev.tipo === 'ponto_facultativo' })
    return '<div class="kx-page-heading"><div><p class="kx-kicker">Feriados e pontos facultativos</p><h1>Calendário</h1>' +
      '<p>Visão mensal com cores nas datas e lista dos próximos 60 dias.</p></div>' +
      '<button class="kx-button kx-button-primary" data-action="recarregar">↻ Recarregar</button></div>' +
      alerta() +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Calendário mensal</h2>' +
      '<p>Navegue pelos meses para ver feriados e pontos facultativos.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + (doMes ? doMes.length + ' no mês' : 'Carregando…') + '</span></div>' +
      '<div class="kx-card-body">' + markupCalendario() + '</div></div>' +
      '<div class="kx-grid kx-grid-2" style="margin-top:16px">' +
      '<div class="kx-card"><div class="kx-card-head"><h2>Próximos eventos</h2>' +
      '<span class="kx-badge kx-badge-info">' + eventos.length + ' evento(s)</span></div>' +
      '<div class="kx-card-body" style="padding:0">' + tabelaEventos(eventos, 'Nenhum evento no período.') + '</div></div>' +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Pontos facultativos confirmados no mês</h2><p>Inclui datas passadas do mês selecionado.</p></div>' +
      '<span class="kx-badge kx-badge-warn">' + pfs.length + ' confirmado(s)</span></div>' +
      '<div class="kx-card-body" style="padding:0">' + tabelaEventos(pfs, 'Nenhum ponto facultativo confirmado neste mês.') + '</div></div>' +
      '</div>'
  }

  function paginaConsultaPF() {
    const registro = state.consultaPF || {}
    const consulta = registro.consulta || null
    const resultados = (consulta && consulta.resultados) || []
    const confirmados = (registro.pontos || (consulta && consulta.pontos_confirmados) || []).filter(function (item) {
      return item.confirmado !== false && item.tipo === 'ponto_facultativo' && item.data >= dataHojeISO()
    })
    const quando = consulta && consulta.consultado_em
      ? new Date(consulta.consultado_em).toLocaleString('pt-BR')
      : 'Ainda não consultado'
    const listaResultados = resultados.length
      ? '<ul class="ks-pf-results">' + resultados.map(function (item) {
        const datas = (item.datas || []).map(dataBR).join(', ')
        const url = /^https?:\/\//i.test(item.link || '') ? item.link : ''
        return '<li class="ks-pf-result"><p class="ks-pf-result-title"><strong>' + (url
          ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(item.titulo) + '</a>'
          : esc(item.titulo)) + '</strong></p><small class="ks-pf-result-meta">' + esc(item.fonte || 'Fonte não identificada') +
          (item.publicado ? ' · publicado em ' + dataBR(item.publicado) : '') +
          (datas ? ' · possível data: ' + esc(datas) : '') + '</small></li>'
      }).join('') + '</ul>'
      : '<p class="ks-pf-empty">' + (consulta
        ? 'Nenhuma notícia recente sobre ponto facultativo foi encontrada nas fontes consultadas.'
        : 'Faça uma consulta para verificar notícias novas antes de agendar a rotina.') + '</p>'
    const listaConfirmados = confirmados.length
      ? '<div class="kx-table-wrap"><table class="kx-table"><thead><tr><th>Data</th><th>Ponto facultativo confirmado</th><th>Origem</th></tr></thead><tbody>' +
        confirmados.map(function (item) {
          const url = /^https?:\/\//i.test(item.link || '') ? item.link : ''
          return '<tr><td>' + dataBR(item.data) + '</td><td>' + esc(item.nome) + '</td><td>' + (url
            ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(item.fonte || 'Abrir fonte oficial') + '</a>'
            : esc(item.fonte || 'Fonte não informada')) + '</td></tr>'
        }).join('') + '</tbody></table></div>'
      : '<p class="ks-pf-empty">Nenhum ponto facultativo confirmado futuro no calendário.</p>'

    return '<div class="kx-page-heading"><div><p class="kx-kicker">Operação</p><h1>Consulta de pontos facultativos</h1>' +
      '<p>Busque publicações recentes e confirme quais datas já estão no calendário.</p></div>' +
      '<div class="ks-actions"><a class="kx-button kx-button-secondary" href="https://donavera.pb.gov.br/consulta/" target="_blank" rel="noopener noreferrer">Pesquisar no DOE-PB ↗</a>' +
      '<button class="kx-button kx-button-primary" data-action="consultar-pf">⌕ Buscar atualizações</button></div></div>' +
      alerta() +
      '<div class="kx-alert kx-alert-info" style="margin-bottom:16px"><div><strong>Busca sem efeito no agendamento</strong>' +
      '<p>Atualiza notícias e registros oficiais. As tarefas só mudam quando você solicita o agendamento.</p></div></div>' +
      '<div class="kx-grid kx-grid-3" style="margin-bottom:16px">' +
      stat('Última busca', quando, consulta && consulta.ok ? 'Consulta concluída' : (consulta && consulta.erro ? 'A busca encontrou um erro' : 'Ainda não consultado')) +
      stat('Resultados sobre ponto facultativo', consulta ? (consulta.total_relevantes || 0) : '—', consulta ? ((consulta.noticias_novas || 0) + ' publicação(ões) nova(s)') : 'Aguardando consulta') +
      stat('Datas confirmadas no calendário', confirmados.length, 'Pontos facultativos futuros') +
      '</div>' +
      (consulta && consulta.erro ? '<div class="kx-alert kx-alert-danger" style="margin-bottom:16px"><div><strong>Não foi possível concluir a consulta</strong><p>' + esc(consulta.erro) + '</p></div></div>' : '') +
      (consulta && consulta.avisos && consulta.avisos.length ? '<div class="kx-alert kx-alert-info" style="margin-bottom:16px"><div><strong>Algumas fontes não responderam</strong><p>' + esc(consulta.avisos.join(' · ')) + '</p></div></div>' : '') +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Publicações encontradas</h2><p>Abra a fonte para conferir o ato e as datas indicadas.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + resultados.length + ' resultado(s)</span></div><div class="kx-card-body">' + listaResultados + '</div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Datas confirmadas no calendário</h2><p>Estas datas serão consideradas pela rotina ao verificar feriados.</p></div>' +
      '<span class="kx-badge kx-badge-warn">' + confirmados.length + ' data(s)</span></div><div class="kx-card-body" style="padding:' + (confirmados.length ? '0' : '8px') + '">' + listaConfirmados + '</div></div>'
  }

  function paginaRotina() {
    const r = (state.cfg && state.cfg.rotina) || {}
    const janelas = r.janelas || []
    const dias = r.dias_semana || []
    const diasBloqueados = r.dias_bloqueados || []
    const jobConsultado = !!state.status
    const jobAtivo = !!(state.status && state.status.automatico_ativo)
    return '<div class="kx-page-heading"><div><p class="kx-kicker">Agendamento</p><h1>Rotina diária</h1>' +
      '<p>Escolha os dias permitidos, exceções e horários. Você pode agendar cada dia manualmente ou ativar o job diário.</p></div>' +
      '<button class="kx-button kx-button-primary" data-action="salvar">Salvar configuração</button></div>' +
      alerta() +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Agendador</h2><p>Configuração lida e gravada em config.json.</p></div></div>' +
      '<div class="kx-card-body">' +
      '<div class="ks-inline" style="margin-bottom:16px">' +
      check('rotina.habilitada', 'Rotina habilitada') +
      check('rotina.pular_feriado', 'Pular feriados') +
      check('rotina.pular_ponto_facultativo', 'Pular pontos facultativos') +
      '</div>' +
      '<div class="kx-form ks-form-grid">' +
      campo('Programa a executar', 'rotina.programa', r.programa) +
      campo('Prefixo da tarefa', 'rotina.prefixo_tarefa', r.prefixo_tarefa) +
      campo('Pasta de log', 'rotina.log_dir', r.log_dir) +
      '</div>' +
      '<div style="margin-top:16px"><span class="ks-section-title">Dias permitidos para agendar</span><div class="ks-inline">' +
      DIAS.map(function (dia) {
        const marcado = dias.indexOf(dia[0]) >= 0 ? ' checked' : ''
        return '<label class="kx-check" style="font-size:12px"><input type="checkbox" data-dia="' + dia[0] + '" data-dia-lista="dias_semana"' + marcado + '> ' +
          esc(dia[1]) + ' <span class="kx-muted">(' + dia[0] + ')</span></label>'
      }).join('') +
      '</div><span class="ks-section-title" style="margin-top:12px">Dias bloqueados</span>' +
      '<p class="kx-form-hint" style="margin:-3px 0 8px">Os dias permitidos definem a regra geral. Use os bloqueados para criar exceções: se um dia estiver marcado nas duas listas, ele não será agendado.</p><div class="ks-inline">' +
      DIAS.map(function (dia) {
        const marcado = diasBloqueados.indexOf(dia[0]) >= 0 ? ' checked' : ''
        return '<label class="kx-check" style="font-size:12px"><input type="checkbox" data-dia="' + dia[0] + '" data-dia-lista="dias_bloqueados"' + marcado + '> ' +
          esc(dia[1]) + '</label>'
      }).join('') +
      '</div><p class="kx-form-hint" style="margin-top:10px">Se um dia permitido for pulado por feriado ou ponto facultativo, a rotina tentará repor esse dia no próximo dia não bloqueado da mesma semana, mesmo que ele não esteja marcado como permitido.</p></div>' +
      '<div class="ks-auto-config">' +
      '<div class="ks-auto-heading"><div><span class="ks-auto-eyebrow">AGENDAMENTO</span><h3>Como preparar os horários</h3><p>Escolha se você vai solicitar o agendamento ou se o Windows vai verificar a rotina diariamente.</p></div>' +
      '<span class="ks-auto-mode ' + (r.modo_agendamento === 'automatico' ? 'is-auto' : 'is-manual') + '">' + (r.modo_agendamento === 'automatico' ? 'Automático' : 'Manual') + '</span></div>' +
      '<div class="ks-auto-fields">' +
      '<label class="ks-auto-field"><span class="ks-auto-label">Modo de agendamento</span><small>Escolha como os horários do dia serão criados.</small><select class="kx-input" data-bind="rotina.modo_agendamento"><option value="manual"' + ((r.modo_agendamento || 'manual') === 'manual' ? ' selected' : '') + '>Manual — criar quando eu pedir</option><option value="automatico"' + (r.modo_agendamento === 'automatico' ? ' selected' : '') + '>Automático — verificar diariamente</option></select></label>' +
      '<label class="ks-auto-field"><span class="ks-auto-label">Horário da verificação diária</span><small>Hora em que o Windows confere a rotina e prepara os horários do dia.</small><input class="kx-input" type="time" data-bind="rotina.hora_automacao" value="' + esc(r.hora_automacao || '06:00') + '"></label>' +
      '<div class="ks-auto-field ks-auto-state"><span class="ks-auto-label">Tarefa automática no Windows</span><small>Indica se o job diário está cadastrado no Agendador de Tarefas.</small><strong class="' + (jobAtivo ? 'is-active' : 'is-inactive') + '">' + (jobAtivo ? 'Ativo' : (jobConsultado ? 'Desativado' : 'Consultando…')) + '</strong></div>' +
      '</div><p class="kx-form-hint ks-auto-hint">Manual: use “Criar horários de hoje” quando quiser preparar o dia. Automático: salve e ative o job para o Windows verificar a rotina no horário escolhido. Se o computador reiniciar, o Windows tentará fazer a verificação quando voltar; desligado, ele não executa tarefas.</p>' +
      '<div class="ks-actions" style="margin-top:10px">' +
      botaoWindows('auto-ativar', 'kx-button kx-button-primary', 'Salvar e ativar job automático') +
      botaoWindows('auto-desativar', 'kx-button kx-button-secondary', 'Desativar job automático') +
      '</div>' +
      '<p class="kx-form-hint" style="margin-top:12px">O programa pode ser relativo à pasta do projeto (ex.: sedulis.bat) ou um caminho absoluto.</p>' +
      '</div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Janelas de horário</h2>' +
      '<p>O horário final recebe um deslocamento aleatório entre o delta mínimo e máximo.</p></div>' +
      '<button class="kx-button kx-button-secondary" data-action="add-janela">+ Janela</button></div>' +
      '<div class="kx-card-body">' +
      '<div class="kx-table-wrap"><table class="kx-table ks-janelas"><thead><tr>' +
      '<th>Nome</th><th>Hora</th><th>Minuto</th><th>Delta mín</th><th>Delta máx</th><th>Ações</th>' +
      '</tr></thead><tbody>' +
      (janelas.length ? janelas.map(function (j, i) {
        return '<tr>' +
          '<td><input class="kx-input" style="min-width:90px" data-bind="rotina.janelas.' + i + '.nome" value="' + esc(j.nome) + '"></td>' +
          '<td><input class="kx-input" type="number" data-tipo="int" data-bind="rotina.janelas.' + i + '.hora" value="' + esc(j.hora) + '"></td>' +
          '<td><input class="kx-input" type="number" data-tipo="int" data-bind="rotina.janelas.' + i + '.minuto" value="' + esc(j.minuto) + '"></td>' +
          '<td><input class="kx-input" type="number" data-tipo="int" data-bind="rotina.janelas.' + i + '.delta_min" value="' + esc(j.delta_min) + '"></td>' +
          '<td><input class="kx-input" type="number" data-tipo="int" data-bind="rotina.janelas.' + i + '.delta_max" value="' + esc(j.delta_max) + '"></td>' +
          '<td><div class="ks-actions"><button class="kx-button kx-button-secondary" data-action="alternar-janela" data-index="' + i + '">' + (j.habilitada === false ? 'Habilitar' : 'Desabilitar') + '</button>' +
          '<button class="kx-button kx-button-secondary" data-action="remover-janela" data-index="' + i + '">Remover</button></div></td>' +
          '</tr>'
      }).join('') : '<tr><td colspan="6" class="kx-muted">Nenhuma janela configurada.</td></tr>') +
      '</tbody></table></div></div></div>' +
      cardStatus()
  }

  function paginaPonto() {
    const p = (state.cfg && state.cfg.ponto) || {}
    return '<div class="kx-page-heading"><div><p class="kx-kicker">Automação</p><h1>Ponto</h1>' +
      '<p>Configuração do sedulis_ponto.ps1 (Firefox Marionette).</p></div>' +
      '<button class="kx-button kx-button-primary" data-action="salvar">Salvar configuração</button></div>' +
      alerta() + notaWindows() +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Credenciais e navegador</h2><p>Estes valores alimentam o sedulis.bat.</p></div></div>' +
      '<div class="kx-card-body"><div class="kx-form ks-form-grid">' +
      campo('Matrícula', 'ponto.matricula', p.matricula) +
      campo('URL do SAP', 'ponto.url', p.url) +
      campo('Firefox (vazio = automático)', 'ponto.firefox', p.firefox) +
      campo('Perfil do Firefox', 'ponto.perfil', p.perfil) +
      campo('Pasta de log', 'ponto.log_dir', p.log_dir) +
      campoAjuda('Porta Marionette', 'Porta local usada pelo Firefox para receber os comandos de automação do sistema. Normalmente mantenha 2829; altere apenas se outra aplicação já estiver usando essa porta.', 'ponto.porta_marionette', p.porta_marionette, 'number') +
      '</div>' +
      '<div class="ks-inline" style="margin-top:16px">' +
      check('ponto.dry_run', 'Dry run: não clica em "Registrar o ponto"') +
      '</div></div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Teste seguro</h2>' +
      '<p>Abre a página e verifica os seletores sem registrar ponto.</p></div>' +
      botaoWindows('dryrun', 'kx-button kx-button-secondary', 'Executar DryRun') + '</div>' +
      '<div class="kx-card-body"><p class="kx-muted" style="margin:0">O teste pode levar até alguns minutos enquanto o Firefox inicia e a página carrega.</p></div></div>'
  }

  function paginaConfig() {
    const ponto = (state.historico && state.historico.ponto) || []
    const rotinaHist = (state.historico && state.historico.rotina) || []
    const verificacoes = (state.historico && state.historico.verificacoes) || []
    const windowsHost = !!(state.sistema && state.sistema.windows)
    return '<div class="kx-page-heading"><div><p class="kx-kicker">Sistema</p><h1>Configurações e históricos</h1>' +
      '<p>Acompanhe os registros de ponto, as execuções da rotina e as buscas semanais.</p></div>' +
      '<button class="kx-button kx-button-primary" data-action="recarregar">↻ Atualizar históricos</button></div>' +
      alerta() +
      '<div class="kx-card" style="margin-bottom:16px"><div class="kx-card-head"><div><h2>Execução local</h2>' +
      '<p>O painel e as automações usam os recursos do Windows.</p></div>' +
      (windowsHost ? '<span class="kx-badge kx-badge-ok">Rodando no Windows</span>' : '<span class="kx-badge kx-badge-warn">Windows necessário</span>') + '</div>' +
      '<div class="kx-card-body"><p class="ks-local-help">Para abrir o painel, dê dois cliques em <code>iniciar_ui.bat</code>. Mantenha a janela que abrir ativa enquanto estiver usando o sistema.</p></div></div>' +
      '<div class="kx-card"><div class="kx-card-head"><div><h2>Registros de ponto</h2>' +
      '<p>Extraídos dos logs do sedulis_ponto.ps1, com dia, data e hora.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + ponto.length + ' registro(s)</span></div>' +
      '<div class="kx-card-body" style="padding:0">' + controlesHistorico('ponto', ponto) + tabelaPonto() + '</div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Histórico da rotina</h2>' +
      '<p>Execuções do agendador: tarefas criadas, puladas ou com erro.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + rotinaHist.length + ' execução(ões)</span></div>' +
      '<div class="kx-card-body" style="padding:0">' + controlesHistorico('rotina', rotinaHist) + tabelaRotina() + '</div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><div><h2>Buscas semanais de ponto facultativo</h2>' +
      '<p>Quando a verificação rodou e se encontrou ponto facultativo ou notícias.</p></div>' +
      '<span class="kx-badge kx-badge-info">' + verificacoes.length + ' busca(s)</span></div>' +
      '<div class="kx-card-body" style="padding:0">' + controlesHistorico('verificacoes', verificacoes) + tabelaVerificacoes() + '</div></div>' +
      '<div class="kx-card" style="margin-top:16px"><div class="kx-card-head"><h2>Sobre o Sedulis</h2></div>' +
      '<div class="kx-card-body"><p class="ks-about-lead">Acompanhe o calendário da Paraíba e organize sua rotina de registro de ponto em um só lugar.</p>' +
      '<div class="ks-about-grid">' +
      '<div class="ks-about-item"><strong>Calendário</strong><span>Consulte feriados e pontos facultativos com a origem das informações.</span></div>' +
      '<div class="ks-about-item"><strong>Agendamento</strong><span>Configure os dias e horários e acompanhe as tarefas da semana.</span></div>' +
      '<div class="ks-about-item"><strong>Registro de ponto</strong><span>Execute a rotina no computador Windows e consulte os registros anteriores.</span></div>' +
      '<div class="ks-about-item"><strong>Seus dados</strong><span>As configurações e os históricos ficam armazenados neste computador.</span></div>' +
      '</div></div></div>'
  }

  const PAGES = {
    overview: paginaOverview,
    calendario: paginaCalendario,
    consulta: paginaConsultaPF,
    rotina: paginaRotina,
    ponto: paginaPonto,
    config: paginaConfig,
  }

  // ---------------------------------------------------------------- render
  function atualizarPill() {
    const pill = $('#hoje-pill')
    if (!pill) return
    if (state.hoje && state.hoje.data) {
      pill.textContent = 'Hoje: ' + dataBR(state.hoje.data)
      pill.className = 'kx-badge ' + (state.hoje.bloqueado ? 'kx-badge-warn' : 'kx-badge-ok')
    } else {
      pill.textContent = 'Hoje: —'
      pill.className = 'kx-badge kx-badge-info'
    }
  }

  function render() {
    renderNav()
    const crumb = $('#crumb')
    if (crumb) crumb.textContent = PAGE_TITLES[state.page] || 'Visão geral'
    const page = $('#page')
    if (page) page.innerHTML = state.cfg ? (PAGES[state.page] || paginaOverview)() : carregando()
    atualizarPill()
    marcarTemas()
    if (state.busy) {
      $$('#page [data-action]').forEach(function (botao) { botao.disabled = true })
    }
    if (state.cfg && (state.page === 'overview' || state.page === 'calendario')) {
      garantirEventosAno(state.calAno)
    }
  }

  // ---------------------------------------------------------------- dados
  async function buscarDados(atualizarCalendario) {
    const respostas = await Promise.all([
      api('/api/config'),
      api('/api/calendario/hoje'),
      api('/api/calendario/proximos' + (atualizarCalendario ? '?atualizar=1' : '')),
      api('/api/rotina/status').catch(function () { return null }),
      api('/api/health').catch(function () { return null }),
      api('/api/historico').catch(function () { return null }),
      api('/api/pf/consulta-web').catch(function () { return null }),
    ])
    const cfg = respostas[0]
    if (!cfg || typeof cfg !== 'object') throw new Error('Configuração inválida.')
    state.cfg = cfg
    state.hoje = respostas[1] || null
    state.eventos = (respostas[2] && Array.isArray(respostas[2].eventos)) ? respostas[2].eventos : []
    state.status = respostas[3]
    state.sistema = respostas[4]
    state.historico = respostas[5]
    if (respostas[6]) {
      state.consultaPF = {
        consulta: respostas[6].ultima_consulta || null,
        pontos: respostas[6].pontos || [],
      }
    }
  }

  async function carregar() {
    state.busy = true
    render()
    try {
      await buscarDados()
    } catch (erro) {
      state.msg = { type: 'err', text: 'Falha ao carregar: ' + (erro.message || erro) }
    }
    state.busy = false
    render()
  }

  async function recarregar() {
    if (state.busy) return
    state.busy = true
    state.msg = null
    render()
    const atualizarCal = state.page === 'calendario' || state.page === 'overview'
    try {
      await buscarDados(atualizarCal)
      if (atualizarCal && state.calAno) {
        delete state.eventosAno[state.calAno]
        garantirEventosAno(state.calAno, true)
      }
      state.msg = {
        type: 'ok',
        text: atualizarCal
          ? 'Calendário atualizado nas fontes e dados recarregados.'
          : 'Dados recarregados.',
      }
    } catch (erro) {
      state.msg = { type: 'err', text: erro.message || String(erro) }
    }
    state.busy = false
    render()
  }

  async function executar(acao) {
    if (state.busy) return
    state.busy = true
    state.msg = null
    render()
    try {
      const mensagem = await acao()
      await buscarDados()
      state.msg = mensagem || { type: 'ok', text: 'Operação concluída.' }
    } catch (erro) {
      state.msg = { type: 'err', text: erro.message || String(erro) }
    }
    state.busy = false
    render()
  }

  async function salvarConfig() {
    if (!state.cfg) return
    await executar(async function () {
      const resultado = await api('/api/config', { method: 'POST', body: JSON.stringify(state.cfg) })
      if (resultado && resultado.config) state.cfg = resultado.config
      return { type: 'ok', text: 'Configuração salva em config.json.' }
    })
  }

  // ---------------------------------------------------------------- eventos
  document.addEventListener('input', function (evento) {
    const alvo = evento.target
    if (!state.cfg) return
    if (alvo.dataset && alvo.dataset.bind) {
      let valor = alvo.type === 'checkbox' ? alvo.checked : alvo.value
      if (alvo.dataset.tipo === 'int') valor = Number(valor)
      setPath(state.cfg, alvo.dataset.bind, valor)
    }
    if (alvo.dataset && alvo.dataset.dia) {
      const lista = alvo.dataset.diaLista || 'dias_semana'
      const dias = state.cfg.rotina[lista] || []
      state.cfg.rotina[lista] = alvo.checked
        ? Array.from(new Set(dias.concat([alvo.dataset.dia])))
        : dias.filter(function (dia) { return dia !== alvo.dataset.dia })
    }
  })

  document.addEventListener('change', function (evento) {
    const seletor = evento.target.closest('[data-historico-tamanho]')
    if (!seletor) return
    const tipo = seletor.dataset.historicoTamanho
    if (!state.historicoPaginas[tipo]) return
    state.historicoPaginas[tipo].tamanho = Number(seletor.value) || 5
    state.historicoPaginas[tipo].pagina = 0
    render()
  })

  document.addEventListener('change', function (evento) {
    const seletorMes = evento.target.closest('[data-cal-mes]')
    const seletorAno = evento.target.closest('[data-cal-ano]')
    if (!seletorMes && !seletorAno) return
    if (seletorMes) state.calMes = Number(seletorMes.value) || state.calMes
    if (seletorAno) state.calAno = Number(seletorAno.value) || state.calAno
    render()
    garantirEventosAno(state.calAno)
  })

  document.addEventListener('click', function (evento) {
    if (evento.target.closest('#btn-sidebar')) {
      aplicarSidebar(!state.sidebarRecolhida)
      return
    }

    const link = evento.target.closest('[data-page]')
    if (link) {
      evento.preventDefault()
      irPara(link.dataset.page)
      return
    }

    const tema = evento.target.closest('[data-tema]')
    if (tema) {
      aplicarTema(tema.dataset.tema)
      return
    }

    if (evento.target.closest('[data-fechar-tema]') || evento.target.id === 'theme-backdrop') {
      fecharTema()
      return
    }

    if (evento.target.closest('[data-fechar-dryrun]')) {
      fecharDryRun()
      return
    }

    if (evento.target.closest('#btn-tema')) {
      abrirTema()
      return
    }

    const elementoAcao = evento.target.closest('[data-action]')
    if (!elementoAcao) return
    const acao = elementoAcao.dataset.action

    if (acao === 'recarregar') { recarregar(); return }
    if (acao === 'consultar-pf') {
      executar(async function () {
        const resultado = await api('/api/pf/consultar-web', { method: 'POST', body: '{}' })
        state.consultaPF = {
          consulta: resultado,
          pontos: resultado.pontos_confirmados || [],
        }
        return resultado.ok
          ? { type: 'ok', text: 'Consulta concluída. Confira os resultados e as datas oficiais antes de agendar.' }
          : { type: 'err', text: resultado.erro || 'Não foi possível consultar as fontes na web.' }
      })
      return
    }
    if (acao === 'salvar') { salvarConfig(); return }
    if (acao === 'auto-ativar' || acao === 'auto-desativar') {
      const ativar = acao === 'auto-ativar'
      executar(async function () {
        if (ativar) {
          const salvo = await api('/api/config', { method: 'POST', body: JSON.stringify(state.cfg) })
          if (salvo && salvo.config) state.cfg = salvo.config
        }
        const resultado = await api('/api/rotina/automatico', {
          method: 'POST',
          body: JSON.stringify({ ativar: ativar, hora: state.cfg.rotina.hora_automacao || '06:00' }),
        })
        return resultado && resultado.ok
          ? { type: 'ok', text: ativar ? 'Job automático diário ativado no Agendador do Windows.' : 'Job automático desativado; o modo manual continua disponível.' }
          : { type: 'err', text: (resultado && resultado.error) || 'Não foi possível alterar o job automático.' }
      })
      return
    }
    if (acao === 'historico-anterior' || acao === 'historico-proxima') {
      const pag = state.historicoPaginas[elementoAcao.dataset.tipoHistorico]
      if (pag) {
        pag.pagina = Math.max(0, pag.pagina + (acao === 'historico-anterior' ? -1 : 1))
        render()
      }
      return
    }
    if (acao === 'abrir-tema') { abrirTema(); return }
    if (acao === 'ir-rotina') { irPara('rotina'); return }
    if (acao === 'cal-prev') { avancarMes(-1); return }
    if (acao === 'cal-next') { avancarMes(1); return }
    if (acao === 'cal-hoje') { irMesAtual(); return }

    if ((acao === 'agendar' || acao === 'dryrun') && !windowsDisponivel()) {
      state.msg = {
        type: 'info',
        text: 'Esta ação exige o painel local no Windows. Inicie-o com iniciar_ui.bat.',
      }
      render()
      return
    }

    if (acao === 'agendar') {
      executar(async function () {
        await api('/api/config', { method: 'POST', body: JSON.stringify(state.cfg) })
        const resultado = await api('/api/rotina/agendar', { method: 'POST', body: '{}' })
        const log = (state.cfg && state.cfg.rotina && state.cfg.rotina.log_dir) || 'D:\\sedulis_log'
        return resultado && resultado.ok
          ? { type: 'ok', text: 'Agendador executado. Veja o log em ' + log + '.' }
          : { type: 'err', text: (resultado && resultado.error) || 'Falha ao executar o agendador.' }
      })
      return
    }

    if (acao === 'status') {
      executar(async function () {
        const status = await api('/api/rotina/status')
        state.status = status
        const total = (status && status.tarefas ? status.tarefas.length : 0)
        return { type: 'ok', text: 'Status atualizado: ' + total + ' tarefa(s) encontrada(s).' }
      })
      return
    }

    if (acao === 'dryrun') {
      if (!window.confirm('Executar DryRun do ponto? Abre o Firefox e verifica a página, sem registrar ponto.')) return
      executarDryRun()
      return
    }

    if (acao === 'add-janela') {
      if (!state.cfg) return
      state.cfg.rotina.janelas = (state.cfg.rotina.janelas || []).concat([
        { nome: 'nova', hora: 8, minuto: 0, delta_min: -10, delta_max: 10, habilitada: true },
      ])
      render()
      return
    }

    if (acao === 'alternar-janela') {
      if (!state.cfg) return
      const indice = Number(elementoAcao.dataset.index)
      const janela = state.cfg.rotina.janelas[indice]
      if (janela) {
        janela.habilitada = janela.habilitada === false
        render()
      }
      return
    }

    if (acao === 'remover-janela') {
      if (!state.cfg) return
      const indice = Number(elementoAcao.dataset.index)
      if (Number.isInteger(indice)) {
        state.cfg.rotina.janelas.splice(indice, 1)
        render()
      }
    }
  })

  document.addEventListener('keydown', function (evento) {
    if (evento.key === 'Escape') {
      if ($('#dryrun-backdrop.open')) fecharDryRun()
      else fecharTema()
    }
  })

  // ------------------------------------------------------------------ init
  document.addEventListener('DOMContentLoaded', function () {
    const paginaInicial = location.hash.replace('#', '')
    if (PAGE_TITLES[paginaInicial]) state.page = paginaInicial

    const opcoes = $('#theme-options')
    if (opcoes) opcoes.innerHTML = markupTemas()
    aplicarTema(lerTema())
    aplicarSidebar(lerSidebar())

    const atualizar = $('#btn-atualizar')
    if (atualizar) atualizar.addEventListener('click', recarregar)

    render()
    carregar()
  })
})()
