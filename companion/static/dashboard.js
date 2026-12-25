import { api, json, el } from './api.js'

const panel = document.getElementById('panel')
const CATEGORIES = ['about', 'likes', 'dislikes', 'people', 'plans', 'other']
let days = 30
let hooks = {}
let shown = 0

export async function showPanel(view, options) {
  hooks = options
  const views = { overview, memory, persona, settings }
  const ticket = ++shown
  panel.replaceChildren(el('p', { className: 'hint', textContent: 'Loading' }))
  try {
    const content = await (views[view] ?? overview)()
    if (ticket === shown) panel.replaceChildren(...content)
  } catch (error) {
    const again = el('button', { type: 'button', textContent: 'Try again' })
    again.onclick = () => showPanel(view, options)
    if (ticket === shown) panel.replaceChildren(el('p', { textContent: error.message }), again)
  }
}

const button = (textContent, onclick, className = '') => el('button', { type: 'button', textContent, onclick, className })

// run an action and show its failure next to the control
const attempt = async (output, action) => {
  try {
    output.textContent = ''
    await action()
  } catch (error) {
    output.textContent = error.message
  }
}

function select(values, value, names = values) {
  const node = el('select', {}, ...values.map((v, i) => el('option', { value: v, textContent: names[i] })))
  node.value = value
  return node
}

const card = (...children) => el('section', { className: 'card' }, ...children)

// ---- charts: one series each, hover for the value, table below for the same data
function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value)
  node.append(...children)
  return node
}

const H = 180, BASE = 154, TOP = 22

function chart(title, rows, { line, max } = {}) {
  // drawn at the real width, so labels stay the same size on every screen
  const W = Math.min(920, Math.max(260, panel.clientWidth - 42))
  const heading = el('h2', { textContent: title })
  if (!rows.some((r) => r.value)) return card(heading, el('p', { className: 'hint', textContent: 'Nothing to show yet. Chat for a while and it will fill in.' }))
  const top = max ?? Math.max(...rows.map((r) => r.value ?? 0))
  const step = W / rows.length
  const x = (i) => i * step + step / 2
  const y = (v) => BASE - (v / top) * (BASE - TOP)
  const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': `${title}. The table below has the values.` },
    svg('line', { x1: 0, x2: W, y1: BASE, y2: BASE, class: 'axis' }),
    svg('text', { x: 0, y: 12 }, String(top)))
  if (line) {
    // gaps stay gaps: a day without data breaks the line
    let path = '', pen = 'M'
    rows.forEach((r, i) => {
      if (r.value == null) pen = 'M'
      else { path += `${pen}${x(i)} ${y(r.value)}`; pen = 'L' }
    })
    root.append(svg('path', { d: path, class: 'mood' }))
  }
  rows.forEach((r, i) => {
    const tip = () => svg('title', {}, `${r.name}: ${r.value ?? 'no data'}`)
    if (r.value) {
      if (line) root.append(svg('circle', { cx: x(i), cy: y(r.value), r: 4, class: 'mood' }))
      else {
        const width = Math.min(Math.max(step - 2, 1), 28)
        root.append(svg('rect', { x: x(i) - width / 2, y: y(r.value), width, height: BASE - y(r.value), rx: Math.min(4, width / 2) }))
      }
    }
    root.append(svg('rect', { x: i * step, y: 0, width: step, height: BASE, class: 'hit' }, tip()))
  })
  root.append(svg('text', { x: 0, y: H - 4 }, rows[0].name), svg('text', { x: W, y: H - 4, 'text-anchor': 'end' }, rows.at(-1).name))
  const table = el('table', {}, ...rows.map((r) => el('tr', {}, el('td', { textContent: r.name }), el('td', { textContent: r.value ?? 'no data' }))))
  return card(heading, root, el('details', {}, el('summary', { textContent: 'Show as a table' }), table))
}

async function overview() {
  const [stats, health] = await Promise.all([json(`/api/stats?days=${days}`), json('/api/health')])
  const t = stats.totals
  const figures = [['Messages', t.messages], ['Sent by voice', t.voice_messages], ['Days talked', t.days_talked],
    ['Day streak', t.current_streak], ['Things remembered', t.facts]]
  const range = select(['7', '30', '90'], String(days), ['Last 7 days', 'Last 30 days', 'Last 90 days'])
  range.setAttribute('aria-label', 'Time range')
  range.onchange = () => { days = Number(range.value); showPanel('overview', hooks) }
  const date = (iso) => new Date(`${iso}T00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  const o = health.ollama
  const speech = { ready: 'loaded', not_loaded: 'downloaded, loads on first use', missing: 'not downloaded', error: 'failed to load' }
  const lines = [
    o.ok ? `Ollama ${o.version} is running.` : 'Ollama is not running. Start it to chat.',
    o.model_installed ? `Model ${o.model} is installed${o.loaded ? `, ${o.gpu_percent}% on the graphics card` : ''}.` : `Model ${o.model} is not installed.`,
    `Listening: ${speech[health.stt.state]}. Speaking: ${speech[health.tts.state]}.`,
    stats.speed.avg_first_token_ms == null ? '' : `She starts replying after ${(stats.speed.avg_first_token_ms / 1000).toFixed(1)} s on average.`,
    `Your data takes ${(health.database.size_bytes / 1024 / 1024).toFixed(2)} MB on this computer.`,
  ].filter(Boolean)
  return [
    el('div', { className: 'figures' }, ...figures.map(([name, value]) => el('div', {}, el('strong', { textContent: value }), el('span', { textContent: name })))),
    el('div', { className: 'toolbar' }, range),
    chart('Messages per day', stats.daily.map((d) => ({ name: date(d.date), value: d.messages }))),
    chart('Your mood, 1 to 5', stats.daily.map((d) => ({ name: date(d.date), value: d.mood_avg })), { line: true, max: 5 }),
    el('p', { className: 'hint note', textContent: `An estimate by the model from what you write, not a diagnosis. ${stats.moods.map((m) => `${m.label} ${m.count}`).join(', ')}` }),
    chart('When you talk (hour of day, all time)', stats.hours.map((value, hour) => ({ name: `${String(hour).padStart(2, '0')}:00`, value }))),
    card(el('h2', { textContent: 'Health' }), el('ul', { className: 'health' }, ...lines.map((textContent) => el('li', { textContent })))),
  ]
}

async function memory() {
  const { facts } = await json('/api/facts')
  const status = el('p', { role: 'alert' })
  const reload = () => showPanel('memory', hooks)
  const text = el('input', { type: 'text', maxLength: 300, required: true, placeholder: 'Something she should remember' })
  text.setAttribute('aria-label', 'New memory')
  const category = select(CATEGORIES, 'about')
  category.setAttribute('aria-label', 'Category')
  const form = el('form', { className: 'row' }, text, category, el('button', { textContent: 'Add', className: 'primary' }))
  form.onsubmit = (event) => {
    event.preventDefault()
    attempt(status, async () => {
      await api('/api/facts', { method: 'POST', body: { text: text.value.trim(), category: category.value } })
      await reload()
    })
  }
  const rows = facts.map((fact) => {
    const input = el('input', { type: 'text', value: fact.text, maxLength: 300 })
    input.setAttribute('aria-label', 'Memory')
    const kind = select(CATEGORIES, fact.category)
    kind.setAttribute('aria-label', 'Category')
    const save = (body) => attempt(status, async () => { await api(`/api/facts/${fact.id}`, { method: 'PATCH', body }); await reload() })
    input.onchange = () => input.value.trim() && save({ text: input.value.trim() })
    kind.onchange = () => save({ category: kind.value })
    const remove = button('Delete', () => {
      if (remove.textContent === 'Delete') { remove.textContent = 'Confirm delete'; return }
      attempt(status, async () => { await api(`/api/facts/${fact.id}`, { method: 'DELETE' }); await reload() })
    }, 'danger')
    remove.onblur = () => { remove.textContent = 'Delete' }
    return el('div', { className: 'row' }, input, kind, button(fact.pinned ? 'Unpin' : 'Pin', () => save({ pinned: !fact.pinned })), remove)
  })
  return [
    el('h2', { textContent: 'What she remembers' }),
    el('p', { className: 'hint', textContent: 'Edit a line and press Tab to save. Pinned lines are always remembered first.' }),
    form, status,
    rows.length ? card(...rows) : el('p', { className: 'hint', textContent: 'Nothing yet. She picks things up as you chat, or add one above.' }),
  ]
}

async function persona() {
  const current = await json('/api/persona')
  const fields = [['name', 'Name', 40], ['age', 'Age (18 or older)'], ['calls_user', 'What she calls you', 40],
    ['personality', 'Personality', 800], ['speaking_style', 'How she talks', 400], ['backstory', 'Backstory', 1200]]
  const inputs = {}
  const labels = fields.map(([key, label, max]) => {
    const long = max > 100
    const input = el(long ? 'textarea' : 'input', { value: current[key] })
    if (max) input.maxLength = max
    if (key === 'age') Object.assign(input, { type: 'number', min: 18, max: 99, value: current.age })
    if (key === 'name') input.required = true
    if (long) input.rows = 3
    inputs[key] = input
    return el('label', {}, label, input)
  })
  const status = el('p', { role: 'status' })
  const form = el('form', { className: 'form' }, ...labels,
    el('div', { className: 'row' }, el('button', { textContent: 'Save', className: 'primary' }),
      button('Reset to default', () => attempt(status, async () => { await api('/api/persona/reset', { method: 'POST' }); await showPanel('persona', hooks) }))),
    status)
  form.onsubmit = (event) => {
    event.preventDefault()
    attempt(status, async () => {
      const body = Object.fromEntries(Object.entries(inputs).map(([k, v]) => [k, k === 'age' ? Number(v.value) : v.value]))
      await api('/api/persona', { method: 'PUT', body })
      document.getElementById('her-name').textContent = body.name
      status.textContent = 'Saved.'
    })
  }
  return [el('h2', { textContent: 'Who she is' }), form]
}

async function settings() {
  const [current, installed] = await Promise.all([json('/api/settings'), json('/api/models').catch(() => ({ models: [] }))])
  const status = el('p', { role: 'status' })
  const save = (body) => attempt(status, async () => { await api('/api/settings', { method: 'PATCH', body }); status.textContent = 'Saved.' })
  const names = [...new Set([current.model, ...installed.models.map((m) => m.name)])]
  const model = select(names, current.model)
  model.onchange = () => save({ model: model.value })
  const style = select(['mirror', 'tamil', 'tanglish', 'english'], current.language_style, ['Same as mine', 'Tamil script', 'Tanglish', 'English'])
  style.onchange = () => save({ language_style: style.value })
  const speed = el('input', { type: 'range', min: 0.7, max: 1.3, step: 0.05, value: current.voice_speed })
  speed.onchange = () => save({ voice_speed: Number(speed.value) })
  const check = (key, label) => {
    const input = el('input', { type: 'checkbox', checked: current[key] })
    input.onchange = () => save({ [key]: input.checked })
    return el('label', { className: 'check' }, input, label)
  }
  const confirm = el('input', { type: 'text', autocomplete: 'off' })
  const wipe = button('Delete all messages', () => attempt(status, async () => {
    await api('/api/messages', { method: 'DELETE', body: { confirm: confirm.value } })
    confirm.value = ''
    wipe.disabled = true
    hooks.onAllDeleted()
    status.textContent = 'All messages are deleted. Memories are kept.'
  }), 'danger')
  wipe.disabled = true
  confirm.oninput = () => { wipe.disabled = confirm.value !== 'DELETE' }
  return [
    el('h2', { textContent: 'Settings' }),
    el('div', { className: 'form' },
      el('label', {}, 'Chat model', model),
      el('label', {}, 'Her language', style),
      el('label', {}, 'Voice speed', speed),
      check('speak_replies', 'Speak replies aloud'),
      check('remember_facts', 'Remember things I tell her'),
      el('h2', { textContent: 'Delete history' }),
      el('label', {}, 'Type DELETE to erase every message. This cannot be undone.', confirm),
      el('div', { className: 'row' }, wipe),
      status),
  ]
}
