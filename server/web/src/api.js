const TOKEN_KEY = 'pocketclaude_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

async function request(path, options = {}) {
  let res
  try {
    res = await fetch(`/admin/api${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
        ...(options.headers || {}),
      },
    })
  } catch {
    throw new ApiError(0, 'Server unreachable — is PocketClaude running?')
  }
  if (res.status === 401) throw new ApiError(401, 'Invalid admin token')
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    throw new ApiError(res.status, data?.detail || `Request failed (${res.status})`)
  }
  return data
}

export const api = {
  getConfig: () => request('/config'),
  putConfig: (body) => request('/config', { method: 'PUT', body: JSON.stringify(body) }),
  addKey: (pid, body) => request(`/providers/${pid}/keys`, { method: 'POST', body: JSON.stringify(body) }),
  deleteKey: (pid, index) => request(`/providers/${pid}/keys/${index}`, { method: 'DELETE' }),
  toggleProvider: (pid, enabled) =>
    request(`/providers/${pid}/toggle`, { method: 'POST', body: JSON.stringify({ enabled }) }),
  testProvider: (pid) => request(`/providers/${pid}/test`, { method: 'POST' }),
  addCustom: (body) => request('/providers/custom', { method: 'POST', body: JSON.stringify(body) }),
  deleteCustom: (pid) => request(`/providers/${pid}`, { method: 'DELETE' }),
  getUsage: (days = 7) => request(`/usage?days=${days}`),
  getEvents: (limit = 200) => request(`/events?limit=${limit}`),
  getStatus: () => request('/status'),
}
