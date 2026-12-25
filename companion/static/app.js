import { api, json, el } from './api.js'
import * as voice from './voice.js'
import { showPanel } from './dashboard.js'

const $ = (id) => document.getElementById(id)
const log = $('log'), list = $('messages'), box = $('text'), notice = $('notice'), mic = $('mic'), micText = $('mic-text')
let settings = { speak_replies: true, mic_language: 'ta' }
let oldest = null
let replying = null // AbortController while she answers

function complain(error) {
  notice.querySelector('span').textContent = error.message ?? String(error)
  notice.hidden = false
}
notice.querySelector('button').onclick = () => { notice.hidden = true }

function bubble(message) {
  const item = el('li', { className: message.role })
  const text = el('span', { textContent: message.content })
  item.append(text)
  item.text = text
  if (message.id) decorate(item, message)
  return item
}

function decorate(item, message) {
  if (message.role === 'user') {
    if (message.source !== 'voice') return
    const edit = el('button', { type: 'button', textContent: 'Edit and resend' })
    edit.onclick = () => { box.value = item.text.textContent; box.focus() }
    item.append(el('small', {}, edit))
    return
  }
  const replay = el('button', { type: 'button', textContent: 'Play' })
  replay.onclick = () => { voice.hush(); voice.say(item.text.textContent, complain) }
  item.append(el('small', {}, message.interrupted ? 'Interrupted. ' : '', replay))
}

const scrollDown = () => { log.scrollTop = log.scrollHeight }

async function loadHistory() {
  const page = await json(`/api/messages?limit=50${oldest ? `&before=${oldest}` : ''}`)
  const height = log.scrollHeight
  list.prepend(...page.messages.map(bubble))
  if (page.messages.length) oldest = page.messages[0].id
  $('older').hidden = !page.has_more
  $('empty').hidden = list.children.length > 0
  log.scrollTop = log.scrollHeight - height
}

function busy(on) {
  $('send').hidden = on
  $('stop').hidden = !on
}

async function send(text, source = 'text') {
  if (replying || !text.trim()) return
  voice.hush()
  notice.hidden = true
  $('empty').hidden = true
  const mine = bubble({ role: 'user', content: text })
  const hers = bubble({ role: 'assistant', content: '' })
  if (source === 'voice') decorate(mine, { role: 'user', source })
  list.append(mine, hers)
  scrollDown()
  replying = new AbortController()
  busy(true)
  voice.setState('thinking')
  let accepted = false
  try {
    const response = await api('/api/chat', { method: 'POST', body: { text, source }, signal: replying.signal })
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      const lines = (buffer + value).split('\n')
      buffer = lines.pop()
      for (const line of lines) {
        if (!line) continue
        const event = JSON.parse(line)
        if (event.type === 'start') accepted = true
        if (event.type === 'token') { hers.text.textContent += event.text; scrollDown() }
        if (event.type === 'sentence' && settings.speak_replies) voice.say(event.text, complain)
        if (event.type === 'done') decorate(hers, event.message)
        if (event.type === 'error') complain(event)
      }
    }
  } catch (error) {
    if (error.name !== 'AbortError') complain(error)
    else if (hers.text.textContent) decorate(hers, { role: 'assistant', interrupted: true })
  }
  if (!hers.text.textContent) hers.remove()
  if (!accepted) { mine.remove(); box.value = text }
  replying = null
  busy(false)
  if (!voice.speaking()) voice.setState('idle')
}

function stop() {
  replying?.abort()
  voice.hush()
}

voice.whenQuiet(() => voice.setState(replying ? 'thinking' : 'idle'))
$('dock').onsubmit = (event) => {
  event.preventDefault()
  if (replying) return
  const text = box.value
  box.value = ''
  send(text)
}
box.onkeydown = (event) => {
  // isComposing: Enter must not send half-typed Tamil
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    $('dock').requestSubmit()
  }
}
$('stop').onclick = stop
$('older').onclick = () => loadHistory().catch(complain)

// ---- mic: hold it, or tap once to start and again to send
let pressedAt = 0
let latched = false
let held = false

async function begin() {
  if (held || mic.disabled) return
  held = true
  stop()
  pressedAt = performance.now()
  mic.setAttribute('aria-pressed', 'true')
  micText.textContent = 'Release to send'
  try {
    await voice.startRecording()
  } catch (error) {
    reset()
    complain(error)
  }
}

function reset() {
  held = latched = false
  mic.setAttribute('aria-pressed', 'false')
  micText.textContent = 'Hold to talk'
}

async function finish() {
  if (!held) return
  reset()
  try {
    const heard = await voice.stopRecording($('mic-language').value)
    if (!heard) return
    if (!heard.text) return complain(new Error('I did not catch that. Try again, a little closer to the mic.'))
    if (replying) { box.value = heard.text; return }
    await send(heard.text, 'voice')
  } catch (error) {
    complain(error)
  }
}

function release() {
  if (!held || latched) return
  if (performance.now() - pressedAt < 300) {
    latched = true
    micText.textContent = 'Tap to send'
  } else finish()
}

mic.onpointerdown = (event) => {
  if (event.button !== 0) return
  if (latched) return finish()
  mic.setPointerCapture(event.pointerId)
  begin()
}
mic.onpointerup = mic.onpointercancel = release
mic.onclick = (event) => { if (event.detail === 0) held ? finish() : begin().then(() => { if (held) { latched = true; micText.textContent = 'Press to send' } }) }
document.addEventListener('record-limit', finish)

const typing = () => document.activeElement?.closest('input, textarea, select, button, a, summary')
document.addEventListener('keydown', (event) => {
  if (event.code === 'Space' && !event.repeat && !typing() && !$('talk').hidden) { event.preventDefault(); begin() }
  if (event.key === 'Escape') stop()
})
document.addEventListener('keyup', (event) => { if (event.code === 'Space' && held && !typing()) finish() })

$('mic-language').onchange = async (event) => {
  settings = await json('/api/settings', { method: 'PATCH', body: { mic_language: event.target.value } }).catch((e) => { complain(e); return settings })
}

// ---- views
async function refresh() {
  settings = await json('/api/settings')
  $('mic-language').value = settings.mic_language
  const persona = await json('/api/persona')
  $('her-name').textContent = persona.name
  document.title = persona.name
}

async function route() {
  const view = location.hash.slice(1) || 'talk'
  const talking = view === 'talk'
  $('talk').hidden = !talking
  $('dashboard').hidden = talking
  for (const link of document.querySelectorAll('nav a')) {
    const current = link.dataset.view ? link.dataset.view === (talking ? 'talk' : 'dashboard') : link.hash === `#${view}`
    if (current) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  }
  try {
    await refresh()
    if (talking) scrollDown()
    else await showPanel(view, { onAllDeleted: () => { list.replaceChildren(); oldest = null; $('older').hidden = true; $('empty').hidden = false } })
  } catch (error) {
    complain(error)
  }
}
window.addEventListener('hashchange', route)

async function checkHealth() {
  const health = await json('/api/health')
  if (!health.ollama.ok) complain(new Error('Ollama is not running. Start it, then reload this page.'))
  else if (!health.ollama.model_installed) complain(new Error(`The chat model is missing. Run: ollama pull ${health.ollama.model}`))
  const missing = health.stt.state === 'missing'
  mic.disabled = missing
  if (missing) micText.textContent = 'Voice not downloaded'
}

await route()
await loadHistory().then(scrollDown).catch(complain)
await checkHealth().catch(complain)
