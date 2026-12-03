const AVATAR_COLORS = [
  'linear-gradient(135deg,#6366f1,#8b5cf6)',
  'linear-gradient(135deg,#0ea5e9,#2563eb)',
  'linear-gradient(135deg,#10b981,#059669)',
  'linear-gradient(135deg,#f59e0b,#d97706)',
  'linear-gradient(135deg,#ec4899,#db2777)',
  'linear-gradient(135deg,#8b5cf6,#6d28d9)',
  'linear-gradient(135deg,#14b8a6,#0d9488)',
  'linear-gradient(135deg,#f97316,#ea580c)'
]

export function parseDate(value) {
  if (!value) return null
  if (value instanceof Date) return value
  const string = String(value)
  const normalized = /Z$|[+-]\d{2}:?\d{2}$/.test(string) ? string : `${string}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatDate(value, { time = true, seconds = false } = {}) {
  const date = parseDate(value)
  if (!date) return '—'
  const options = { month: 'short', day: 'numeric', year: 'numeric' }
  if (time) {
    options.hour = '2-digit'
    options.minute = '2-digit'
    if (seconds) options.second = '2-digit'
  }
  return date.toLocaleString(undefined, options)
}

export function formatTime(value) {
  const date = parseDate(value)
  if (!date) return '—'
  return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}

export function formatDay(value) {
  const date = parseDate(value)
  if (!date) return '—'
  const today = new Date()
  const isToday =
    date.getDate() === today.getDate() &&
    date.getMonth() === today.getMonth() &&
    date.getFullYear() === today.getFullYear()
  if (isToday) return 'Today'
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function relativeTime(value) {
  const date = parseDate(value)
  if (!date) return '—'
  const diff = Date.now() - date.getTime()
  const seconds = Math.round(diff / 1000)
  if (seconds < 5) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days}d ago`
  return formatDate(value, { time: false })
}

export function formatNumber(value) {
  const number = Number(value || 0)
  if (number >= 1_000_000) return `${(number / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`
  if (number >= 10_000) return `${(number / 1000).toFixed(1).replace(/\.0$/, '')}k`
  return number.toLocaleString()
}

export function formatBytes(bytes) {
  const value = Number(bytes || 0)
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

export function formatDuration(ms) {
  if (ms === null || ms === undefined) return '—'
  if (ms < 1000) return `${ms} ms`
  return `${(ms / 1000).toFixed(1)} s`
}

export function formatMoney(value, { precise = false } = {}) {
  const number = Number(value || 0)
  if (!number) return '$0.00'
  const digits = precise || Math.abs(number) < 0.01 ? 4 : 2
  return `$${number.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  })}`
}

export function formatTokens(value) {
  const number = Number(value || 0)
  if (number >= 1_000_000) return `${(number / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`
  if (number >= 1_000) return `${(number / 1000).toFixed(1).replace(/\.0$/, '')}k`
  return number.toLocaleString()
}

export function aiErrorLabel(type) {
  const map = {
    auth: 'Authentication',
    rate_limit: 'Rate limit',
    timeout: 'Timeout',
    provider: 'Provider outage',
    network: 'Network error',
    empty_response: 'Empty response',
    invalid_response: 'Invalid response',
    not_configured: 'Not configured',
    budget: 'Budget exhausted',
    worker: 'Worker error',
    other: 'Other'
  }
  return map[type] || type || 'Other'
}

export function initials(name) {
  const clean = (name || '').trim()
  if (!clean) return '?'
  const parts = clean.split(/\s+/).filter(Boolean)
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function avatarStyle(name) {
  let hash = 0
  const clean = name || '?'
  for (let i = 0; i < clean.length; i += 1) {
    hash = (hash * 31 + clean.charCodeAt(i)) >>> 0
  }
  return { background: AVATAR_COLORS[hash % AVATAR_COLORS.length] }
}

export function truncate(value, length = 80) {
  const string = String(value || '')
  if (string.length <= length) return string
  return `${string.slice(0, length - 1)}…`
}

export function messagePreview(text, length = 90) {
  const clean = String(text || '').replace(/\s+/g, ' ').trim()
  if (!clean) return 'No messages yet'
  return truncate(clean, length)
}

export function statusMeta(status) {
  switch (status) {
    case 'running':
      return { label: 'Running', tone: 'green', pulse: true }
    case 'starting':
      return { label: 'Starting', tone: 'amber', pulse: true }
    case 'error':
      return { label: 'Error', tone: 'red' }
    case 'stopped':
      return { label: 'Stopped', tone: 'gray' }
    case 'draft':
      return { label: 'Draft', tone: 'gray' }
    case 'sent':
      return { label: 'Sent', tone: 'green' }
    case 'queued':
      return { label: 'Queued', tone: 'amber' }
    case 'sending':
      return { label: 'Sending', tone: 'amber' }
    case 'failed':
      return { label: 'Failed', tone: 'red' }
    case 'received':
      return { label: 'Received', tone: 'gray' }
    case 'cancelled':
      return { label: 'Cancelled', tone: 'gray' }
    case 'scheduled':
      return { label: 'Scheduled', tone: 'blue' }
    case 'completed':
      return { label: 'Completed', tone: 'green' }
    case 'pending':
      return { label: 'Pending', tone: 'gray' }
    case 'blocked':
      return { label: 'Blocked', tone: 'red' }
    case 'skipped':
      return { label: 'Skipped', tone: 'gray' }
    case 'done':
      return { label: 'Done', tone: 'green' }
    case 'processing':
      return { label: 'Processing', tone: 'blue' }
    default:
      return { label: status || 'Unknown', tone: 'gray' }
  }
}

export function providerLabel(provider) {
  const map = {
    openai: 'OpenAI',
    openrouter: 'OpenRouter',
    ollama: 'Ollama',
    anthropic: 'Anthropic',
    custom: 'Custom'
  }
  return map[provider] || provider || 'Custom'
}

export function providerDefaults(provider) {
  const map = {
    openai: { base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
    openrouter: { base_url: 'https://openrouter.ai/api/v1', model: 'openai/gpt-4o-mini' },
    ollama: { base_url: 'http://localhost:11434/v1', model: 'llama3.2' },
    anthropic: { base_url: 'https://api.anthropic.com/v1', model: 'claude-3-5-haiku-latest' },
    custom: { base_url: '', model: '' }
  }
  return map[provider] || map.custom
}

export function platformName(subscriber) {
  if (!subscriber) return 'Unknown user'
  return subscriber.name || subscriber.username || `User ${subscriber.telegram_id}`
}

export function conversationTitle(conversation) {
  return platformName(conversation?.subscriber)
}
