// Speaking, listening and the ring that follows the real sound.
import { api, json } from './api.js'

const ring = document.getElementById('ring')
const label = document.getElementById('ring-label')
const NAMES = { idle: 'Ready', listening: 'Listening', thinking: 'Thinking', speaking: 'Speaking' }
let audioContext

export function setState(state) {
  ring.dataset.state = state
  label.textContent = NAMES[state]
  if (state === 'idle' || state === 'thinking') ring.style.removeProperty('--level')
}

function meter(source, state) {
  const analyser = audioContext.createAnalyser()
  analyser.fftSize = 512
  source.connect(analyser)
  const data = new Uint8Array(analyser.fftSize)
  let running = true
  const draw = () => {
    if (!running) return
    analyser.getByteTimeDomainData(data)
    const rms = Math.sqrt(data.reduce((sum, v) => sum + (v - 128) ** 2, 0) / data.length) / 128
    if (ring.dataset.state === state) ring.style.setProperty('--level', (1 + Math.min(rms * 3, 0.45)).toFixed(3))
    requestAnimationFrame(draw)
  }
  draw()
  return { analyser, stop: () => { running = false } }
}

function context() {
  audioContext ??= new AudioContext()
  audioContext.resume()
  return audioContext
}

// ---- speaking: fetch ahead, play strictly in order
let queue = []
let playing = null
let generation = 0
let onIdle = () => {}

const fetchAudio = (text) => api('/api/speak', { method: 'POST', body: { text: text.slice(0, 600) } })
  .then((r) => (r.status === 204 ? null : r.arrayBuffer()))

export function say(text, onError) {
  context()
  queue.push({ text, onError })
  if (queue.length <= 2) queue.at(-1).audio ??= fetchAudio(text).catch((e) => { onError(e); return null })
  if (!playing) playNext()
}

async function playNext() {
  const mine = generation
  const item = queue.shift()
  if (!item) {
    playing = null
    onIdle()
    return
  }
  playing = item
  if (queue[0]) queue[0].audio ??= fetchAudio(queue[0].text).catch(() => null)
  item.audio ??= fetchAudio(item.text).catch((e) => { item.onError(e); return null })
  try {
    const bytes = await item.audio
    if (mine !== generation) return
    if (bytes) {
      const buffer = await context().decodeAudioData(bytes)
      if (mine !== generation) return
      const source = audioContext.createBufferSource()
      source.buffer = buffer
      const level = meter(source, 'speaking')
      level.analyser.connect(audioContext.destination)
      item.source = source
      setState('speaking')
      await new Promise((resolve) => { source.onended = resolve; source.start() })
      level.stop()
    }
  } catch (error) {
    item.onError(error)
  }
  if (mine === generation) playNext()
}

export function hush() {
  generation++
  queue = []
  playing?.source?.stop()
  playing = null
  setState('idle')
}

export const speaking = () => playing !== null
export const whenQuiet = (callback) => { onIdle = callback }

// ---- listening
let recording = null

export async function startRecording() {
  if (recording) return
  const session = { cancelled: false }
  recording = session
  hush()
  try {
    session.stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  } catch {
    recording = null
    throw new Error('The microphone is blocked. Allow it for this page in your browser, or type instead.')
  }
  if (recording !== session) return session.stream.getTracks().forEach((t) => t.stop())
  session.level = meter(context().createMediaStreamSource(session.stream), 'listening')
  session.recorder = new MediaRecorder(session.stream)
  session.chunks = []
  session.recorder.ondataavailable = (e) => session.chunks.push(e.data)
  session.started = performance.now()
  session.recorder.start()
  session.limit = setTimeout(() => document.dispatchEvent(new Event('record-limit')), 58000)
  setState('listening')
}

export async function stopRecording(language) {
  const session = recording
  recording = null
  if (!session?.recorder) {
    session?.stream?.getTracks().forEach((t) => t.stop())
    setState('idle')
    return null
  }
  clearTimeout(session.limit)
  await new Promise((resolve) => { session.recorder.onstop = resolve; session.recorder.stop() })
  session.level.stop()
  session.stream.getTracks().forEach((t) => t.stop())
  setState('idle')
  if (performance.now() - session.started < 300) return null
  setState('thinking')
  const blob = new Blob(session.chunks, { type: session.recorder.mimeType || 'audio/webm' })
  try {
    return await json(`/api/transcribe?language=${language}`, { method: 'POST', raw: blob })
  } finally {
    setState('idle')
  }
}
