export async function api(path, { method = 'GET', body, raw, signal } = {}) {
  const headers = {}
  if (body !== undefined && !raw) headers['Content-Type'] = 'application/json'
  if (raw) headers['Content-Type'] = raw.type
  let response
  try {
    response = await fetch(path, { method, headers, signal, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)) })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('The app is not running. Start it again with start.cmd.')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(data?.error?.message ?? `Request failed (${response.status}).`)
  }
  return response
}

export const json = async (path, options) => (await api(path, options)).json()

// text always goes in through textContent, never innerHTML
export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props)
  node.append(...children)
  return node
}
