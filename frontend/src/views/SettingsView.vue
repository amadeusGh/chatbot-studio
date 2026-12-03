<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import Icon from '../components/Icon.vue'
import CopyField from '../components/CopyField.vue'
import { api } from '../lib/api'
import {
  formatBytes,
  formatDate,
  formatNumber,
  relativeTime
} from '../lib/format'
import { useToastStore } from '../stores/toast'
import { useSystemStore } from '../stores/system'
import { useConfirmStore } from '../stores/confirm'

const toast = useToastStore()
const system = useSystemStore()
const confirm = useConfirmStore()

const data = ref(null)
const loading = ref(true)
const error = ref('')
const saving = ref(false)
const savingError = ref('')
let timer = null

const form = reactive({
  public_base_url: '',
  default_ai_base_url: ''
})

const pricing = ref([])
const pricingSaving = ref(false)
const pricingError = ref('')

const password = reactive({
  current: '',
  next: '',
  confirm: ''
})
const passwordSaving = ref(false)
const passwordError = ref('')
const showPasswords = ref(false)

const maintenanceDays = ref(30)
const maintenanceBusy = ref('')

const worker = computed(() => data.value?.worker || { online: false })
const queue = computed(() => data.value?.queue || {})
const counts = computed(() => data.value?.counts || {})
const sys = computed(() => data.value?.system || {})
const admin = computed(() => data.value?.admin || {})

const baseUrl = computed(() => form.public_base_url.trim().replace(/\/$/, ''))
const webhookExample = computed(() =>
  baseUrl.value
    ? `${baseUrl.value}/api/webhooks/telegram/{bot_id}/{secret}`
    : '/api/webhooks/telegram/{bot_id}/{secret}'
)

const passwordValid = computed(
  () =>
    password.current.length > 0 &&
    password.next.length >= 8 &&
    password.next === password.confirm
)

function apply(payload) {
  data.value = payload
  form.public_base_url = payload.public_base_url || ''
  form.default_ai_base_url = payload.default_ai_base_url || 'https://api.openai.com/v1'
  pricing.value = (payload.ai_pricing || []).map((item) => ({ ...item }))
}

async function load({ silent = false } = {}) {
  if (!silent) loading.value = true
  error.value = ''
  try {
    apply(await api.get('/api/settings'))
  } catch (err) {
    error.value = err.message
    if (!silent) toast.error(err.message)
  } finally {
    if (!silent) loading.value = false
  }
}

async function saveSettings() {
  saving.value = true
  savingError.value = ''
  try {
    const updated = await api.put('/api/settings', {
      public_base_url: baseUrl.value,
      default_ai_base_url: form.default_ai_base_url.trim()
    })
    apply(updated)
    toast.success('Global settings saved')
    system.refresh(true)
  } catch (err) {
    savingError.value = err.message
    toast.error(err.message)
  } finally {
    saving.value = false
  }
}

function addPrice() {
  pricing.value.push({
    model: '',
    input_per_million: 0,
    output_per_million: 0
  })
}

function removePrice(index) {
  pricing.value.splice(index, 1)
}

async function savePricing() {
  pricingSaving.value = true
  pricingError.value = ''
  try {
    const updated = await api.put('/api/settings/ai-pricing', {
      items: pricing.value
        .filter((item) => item.model.trim())
        .map((item) => ({
          model: item.model.trim(),
          input_per_million: Number(item.input_per_million) || 0,
          output_per_million: Number(item.output_per_million) || 0
        }))
    })
    pricing.value = (updated.items || []).map((item) => ({ ...item }))
    toast.success('AI model pricing saved')
  } catch (err) {
    pricingError.value = err.message
    toast.error(err.message)
  } finally {
    pricingSaving.value = false
  }
}

async function changePassword() {
  passwordError.value = ''
  if (password.next.length < 8) {
    passwordError.value = 'The new password must be at least 8 characters.'
    return
  }
  if (password.next !== password.confirm) {
    passwordError.value = 'The new passwords do not match.'
    return
  }
  passwordSaving.value = true
  try {
    await api.post('/api/auth/change-password', {
      current_password: password.current,
      new_password: password.next
    })
    password.current = ''
    password.next = ''
    password.confirm = ''
    toast.success('Password updated')
  } catch (err) {
    passwordError.value = err.message
  } finally {
    passwordSaving.value = false
  }
}

async function runMaintenance(action) {
  const descriptions = {
    cleanup_updates: `Delete processed Telegram update records older than ${maintenanceDays.value} days? This keeps duplicate protection for recent updates only.`,
    cleanup_logs: `Delete audit events older than ${Math.max(7, maintenanceDays.value)} days? This cannot be undone.`,
    requeue_failed_jobs: 'Re-queue up to 100 failed AI replies? Conversations will be marked as needing a reply again.'
  }
  const ok = await confirm.ask({
    title: 'Run maintenance task',
    message: descriptions[action],
    confirmLabel: 'Run task',
    tone: action === 'requeue_failed_jobs' ? 'primary' : 'danger'
  })
  if (!ok) return
  maintenanceBusy.value = action
  try {
    const result = await api.post('/api/settings/maintenance', {
      action,
      older_than_days: Number(maintenanceDays.value) || 30
    })
    toast.success(result.message)
    await load({ silent: true })
    system.refresh(true)
  } catch (err) {
    toast.error(err.message)
  } finally {
    maintenanceBusy.value = ''
  }
}

onMounted(() => {
  load()
  timer = window.setInterval(() => {
    if (document.visibilityState === 'visible') load({ silent: true })
  }, 15000)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Settings</h1>
        <p class="page-subtitle">
          Platform-wide configuration, worker health and maintenance.
        </p>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" type="button" :disabled="loading" @click="load()">
          <Icon name="refresh" :size="15" />
          Refresh
        </button>
      </div>
    </div>

    <div v-if="loading && !data" class="split-2">
      <div class="skeleton" style="height: 260px"></div>
      <div class="skeleton" style="height: 260px"></div>
    </div>

    <div v-else-if="error && !data" class="card">
      <div class="empty">
        <div class="empty-icon"><Icon name="alert-circle" :size="22" /></div>
        <h4>Could not load settings</h4>
        <p>{{ error }}</p>
        <button class="btn btn-secondary btn-sm mt-8" type="button" @click="load()">Try again</button>
      </div>
    </div>

    <template v-else-if="data">
      <div v-if="!worker.online" class="banner banner--amber">
        <Icon name="alert-triangle" :size="17" />
        <div class="grow">
          <div class="banner-title">The worker process is offline</div>
          <div class="banner-text">
            Bots cannot receive updates or deliver queued messages. Start the worker from the
            backend directory.
          </div>
        </div>
        <div class="banner-actions">
          <span class="inline-code">python3 worker.py</span>
        </div>
      </div>

      <div class="split-2">
        <div class="card">
          <div class="card-header">
            <div>
              <h3>Public endpoint</h3>
              <div class="sub">Required for webhook bots and generated links</div>
            </div>
            <span class="badge" :class="baseUrl ? 'badge--green' : 'badge--amber'">
              <span class="dot"></span>
              {{ baseUrl ? 'Configured' : 'Not set' }}
            </span>
          </div>
          <div class="card-body">
            <div class="field">
              <label class="label">Public base URL</label>
              <input
                v-model="form.public_base_url"
                class="input mono"
                placeholder="https://bots.example.com"
              />
              <div class="hint">
                The externally reachable HTTPS origin of this app. Webhook bots register
                <span class="inline-code">{{ webhookExample }}</span>. Leave empty if you only use
                long polling.
              </div>
            </div>
            <div class="field">
              <label class="label">Default AI base URL</label>
              <input
                v-model="form.default_ai_base_url"
                class="input mono"
                placeholder="https://api.openai.com/v1"
              />
              <div class="hint">
                Suggested default when creating new bots. Each bot can override it.
              </div>
            </div>

            <div v-if="savingError" class="banner banner--red mt-12" style="margin-bottom: 0">
              <Icon name="alert-circle" :size="15" />
              <div class="grow">{{ savingError }}</div>
            </div>

            <div class="settings-actions">
              <button class="btn btn-primary" type="button" :disabled="saving" @click="saveSettings">
                <span v-if="saving" class="spinner"></span>
                <Icon v-else name="check" :size="15" />
                {{ saving ? 'Saving…' : 'Save settings' }}
              </button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h3>Worker & queue</h3>
              <div class="sub">Background processing health</div>
            </div>
            <span class="badge" :class="worker.online ? 'badge--green' : 'badge--red'">
              <span class="dot"></span>
              {{ worker.online ? 'Online' : 'Offline' }}
            </span>
          </div>
          <div class="card-body">
            <div class="kv-list">
              <div class="kv">
                <span class="k">Worker ID</span>
                <span class="v mono">{{ worker.worker_id || '—' }}</span>
              </div>
              <div class="kv">
                <span class="k">Heartbeat</span>
                <span class="v">{{ worker.heartbeat_at ? relativeTime(worker.heartbeat_at) : '—' }}</span>
              </div>
              <div class="kv">
                <span class="k">Started</span>
                <span class="v">{{ worker.started_at ? formatDate(worker.started_at) : '—' }}</span>
              </div>
              <div class="kv">
                <span class="k">Jobs processed</span>
                <span class="v">{{ formatNumber(worker.jobs_processed || 0) }}</span>
              </div>
              <div class="kv">
                <span class="k">Messages sent</span>
                <span class="v">{{ formatNumber(worker.messages_sent || 0) }}</span>
              </div>
              <div class="kv">
                <span class="k">AI queue</span>
                <span class="v">{{ queue.ai_queued || 0 }} queued · {{ queue.ai_processing || 0 }} working</span>
              </div>
              <div class="kv">
                <span class="k">Outbox</span>
                <span class="v">{{ queue.outbox_queued || 0 }} waiting · {{ queue.outbox_failed || 0 }} failed</span>
              </div>
              <div class="kv">
                <span class="k">AI failures (24h)</span>
                <span class="v" :style="queue.ai_failed_24h ? 'color: var(--red)' : ''">
                  {{ queue.ai_failed_24h || 0 }}
                </span>
              </div>
            </div>

            <div v-if="worker.last_error" class="banner banner--red mt-12" style="margin-bottom: 0">
              <Icon name="alert-triangle" :size="15" />
              <div class="grow tiny">{{ worker.last_error }}</div>
            </div>

            <div class="form-section-title mt-16">Start the worker</div>
            <pre class="code-block">cd backend
python3 worker.py</pre>
            <div class="hint mt-8">
              Run it under systemd, Docker or another supervisor so it restarts automatically.
              Work is persisted in SQLite and resumed after a crash.
            </div>
          </div>
        </div>
      </div>

      <div class="split-2 mt-16">
        <div class="card">
          <div class="card-header">
            <div>
              <h3>Security</h3>
              <div class="sub">Administrator credentials</div>
            </div>
            <span class="badge badge--gray">
              <Icon name="shield" :size="11" /> {{ admin.username }}
            </span>
          </div>
          <div class="card-body">
            <div class="field">
              <label class="label">Current password</label>
              <input
                v-model="password.current"
                class="input"
                :type="showPasswords ? 'text' : 'password'"
                autocomplete="current-password"
              />
            </div>
            <div class="form-grid mt-16">
              <div class="field">
                <label class="label">New password</label>
                <input
                  v-model="password.next"
                  class="input"
                  :type="showPasswords ? 'text' : 'password'"
                  autocomplete="new-password"
                  placeholder="At least 8 characters"
                />
              </div>
              <div class="field">
                <label class="label">Confirm new password</label>
                <input
                  v-model="password.confirm"
                  class="input"
                  :type="showPasswords ? 'text' : 'password'"
                  autocomplete="new-password"
                />
              </div>
            </div>
            <label class="checkbox mt-12">
              <input v-model="showPasswords" type="checkbox" />
              Show passwords
            </label>

            <div v-if="passwordError" class="banner banner--red mt-12" style="margin-bottom: 0">
              <Icon name="alert-circle" :size="15" />
              <div class="grow">{{ passwordError }}</div>
            </div>

            <div class="settings-actions">
              <button
                class="btn btn-primary"
                type="button"
                :disabled="passwordSaving || !passwordValid"
                @click="changePassword"
              >
                <span v-if="passwordSaving" class="spinner"></span>
                <Icon v-else name="lock" :size="15" />
                {{ passwordSaving ? 'Updating…' : 'Update password' }}
              </button>
            </div>

            <div class="section-note flex gap-6 mt-16">
              <Icon name="info" :size="14" />
              <span>
                Last sign-in:
                {{ admin.last_login_at ? formatDate(admin.last_login_at) : '—' }}
              </span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h3>Maintenance</h3>
              <div class="sub">Housekeeping for the SQLite database</div>
            </div>
          </div>
          <div class="card-body">
            <div class="field">
              <label class="label">Older than (days)</label>
              <input v-model.number="maintenanceDays" class="input" type="number" min="1" max="3650" />
              <div class="hint">Log cleanup always keeps at least 7 days.</div>
            </div>

            <div class="settings-section mt-16">
              <div class="flex between gap-12 wrap">
                <div>
                  <div class="strong">Processed Telegram updates</div>
                  <div class="tiny muted mt-4">
                    Remove old duplicate-protection records to keep the table small.
                  </div>
                </div>
                <button
                  class="btn btn-secondary btn-sm"
                  type="button"
                  :disabled="Boolean(maintenanceBusy)"
                  @click="runMaintenance('cleanup_updates')"
                >
                  <span v-if="maintenanceBusy === 'cleanup_updates'" class="spinner" style="width: 13px; height: 13px"></span>
                  <Icon v-else name="database" :size="13" />
                  Clean up
                </button>
              </div>
            </div>

            <div class="settings-section">
              <div class="flex between gap-12 wrap">
                <div>
                  <div class="strong">Audit events</div>
                  <div class="tiny muted mt-4">
                    Delete old activity log entries while keeping recent history.
                  </div>
                </div>
                <button
                  class="btn btn-secondary btn-sm"
                  type="button"
                  :disabled="Boolean(maintenanceBusy)"
                  @click="runMaintenance('cleanup_logs')"
                >
                  <span v-if="maintenanceBusy === 'cleanup_logs'" class="spinner" style="width: 13px; height: 13px"></span>
                  <Icon v-else name="trash" :size="13" />
                  Clean up
                </button>
              </div>
            </div>

            <div class="settings-section">
              <div class="flex between gap-12 wrap">
                <div>
                  <div class="strong">Failed AI replies</div>
                  <div class="tiny muted mt-4">
                    Re-queue failed jobs so the worker tries them again.
                  </div>
                </div>
                <button
                  class="btn btn-secondary btn-sm"
                  type="button"
                  :disabled="Boolean(maintenanceBusy)"
                  @click="runMaintenance('requeue_failed_jobs')"
                >
                  <span v-if="maintenanceBusy === 'requeue_failed_jobs'" class="spinner" style="width: 13px; height: 13px"></span>
                  <Icon v-else name="refresh" :size="13" />
                  Re-queue
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="card mt-16">
        <div class="card-header">
          <div>
            <h3>AI model pricing</h3>
            <div class="sub">
              USD per one million tokens. Used for cost estimates and daily budgets.
            </div>
          </div>
          <span class="badge badge--indigo">{{ pricing.length }} models</span>
        </div>
        <div class="card-body">
          <div v-if="pricing.length" class="table-wrap">
            <table class="table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th style="width: 150px">Input / 1M</th>
                  <th style="width: 150px">Output / 1M</th>
                  <th style="width: 48px"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in pricing" :key="`${index}-${row.model}`">
                  <td>
                    <input
                      v-model="row.model"
                      class="input input-sm mono"
                      placeholder="gpt-4o-mini"
                    />
                  </td>
                  <td>
                    <input
                      v-model.number="row.input_per_million"
                      class="input input-sm"
                      type="number"
                      min="0"
                      step="0.01"
                    />
                  </td>
                  <td>
                    <input
                      v-model.number="row.output_per_million"
                      class="input input-sm"
                      type="number"
                      min="0"
                      step="0.01"
                    />
                  </td>
                  <td>
                    <button
                      class="btn btn-ghost btn-icon btn-sm"
                      type="button"
                      title="Remove model"
                      @click="removePrice(index)"
                    >
                      <Icon name="trash" :size="13" />
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="hint">No model prices configured. Saving restores the built-in defaults.</div>

          <div class="flex between gap-12 wrap mt-12">
            <div class="hint" style="max-width: 560px">
              Matching is forgiving: <span class="inline-code">gpt-4o-mini-2024-07-18</span>
              inherits the price of <span class="inline-code">gpt-4o-mini</span>. Longest match
              wins, so <span class="inline-code">gpt-4o</span> never shadows the mini variant.
              Self-hosted and Ollama models should use zero.
            </div>
            <button class="btn btn-secondary btn-sm" type="button" @click="addPrice">
              <Icon name="plus" :size="13" />
              Add model
            </button>
          </div>

          <div v-if="pricingError" class="banner banner--red mt-12" style="margin-bottom: 0">
            <Icon name="alert-circle" :size="15" />
            <div class="grow">{{ pricingError }}</div>
          </div>

          <div class="settings-actions">
            <button
              class="btn btn-primary"
              type="button"
              :disabled="pricingSaving"
              @click="savePricing"
            >
              <span v-if="pricingSaving" class="spinner"></span>
              <Icon v-else name="check" :size="15" />
              {{ pricingSaving ? 'Saving…' : 'Save pricing' }}
            </button>
          </div>
        </div>
      </div>

      <div class="card mt-16">
        <div class="card-header">
          <div>
            <h3>System</h3>
            <div class="sub">Runtime information and stored data</div>
          </div>
          <span class="badge badge--indigo">v{{ sys.version }}</span>
        </div>
        <div class="card-body">
          <div class="split-3">
            <div class="meta-tile">
              <div class="k">Database</div>
              <div class="v">{{ sys.database }} · {{ formatBytes(sys.db_size_bytes) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Server time</div>
              <div class="v">{{ formatDate(sys.server_time) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Webhook path</div>
              <div class="v mono">{{ data.webhook_path_template }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Bots</div>
              <div class="v">{{ formatNumber(counts.bots) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Subscribers</div>
              <div class="v">{{ formatNumber(counts.subscribers) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Messages</div>
              <div class="v">{{ formatNumber(counts.messages) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Conversations</div>
              <div class="v">{{ formatNumber(counts.conversations) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">Audit events</div>
              <div class="v">{{ formatNumber(counts.events) }}</div>
            </div>
            <div class="meta-tile">
              <div class="k">AI jobs</div>
              <div class="v">{{ formatNumber(counts.ai_jobs) }}</div>
            </div>
          </div>

          <div class="divider"></div>

          <div class="flex between gap-12 wrap">
            <div>
              <div class="strong">Webhook URL template</div>
              <div class="tiny muted mt-4">
                Each bot uses its own secret. The worker registers it automatically.
              </div>
            </div>
            <div style="min-width: 280px">
              <CopyField :value="webhookExample" />
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
