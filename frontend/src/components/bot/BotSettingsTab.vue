<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import CopyField from '../CopyField.vue'
import { api } from '../../lib/api'
import { formatMoney, providerDefaults, providerLabel } from '../../lib/format'
import { useToastStore } from '../../stores/toast'
import { useConfirmStore } from '../../stores/confirm'

const props = defineProps({
  bot: { type: Object, required: true }
})
const emit = defineEmits(['saved', 'deleted'])

const toast = useToastStore()
const confirm = useConfirmStore()

const section = ref('general')
const saving = ref(false)
const deleting = ref(false)
const error = ref('')
const showToken = ref(false)
const showKey = ref(false)
const tokenValue = ref('')
const keyValue = ref('')
const clearKey = ref(false)

// Canned responses
const cannedList = ref([])
const cannedTitle = ref('')
const cannedText = ref('')
const cannedBusy = ref(false)

// Webhook test
const webhookTesting = ref(false)
const webhookResult = ref('')

const providers = ['openai', 'openrouter', 'ollama', 'anthropic', 'custom']

const form = reactive({
  name: '',
  description: '',
  launch_mode: 'polling',
  ai_provider: 'openai',
  ai_base_url: '',
  ai_model: '',
  ai_temperature: 0.7,
  ai_max_tokens: 1024,
  ai_daily_budget_usd: 0,
  system_prompt: '',
  welcome_message: '',
  help_message: '',
  history_limit: 12,
  context_max_chars: 24000
})

function reset() {
  Object.assign(form, {
    name: props.bot.name || '',
    description: props.bot.description || '',
    launch_mode: props.bot.launch_mode || 'polling',
    ai_provider: props.bot.ai_provider || 'openai',
    ai_base_url: props.bot.ai_base_url || '',
    ai_model: props.bot.ai_model || '',
    ai_temperature: props.bot.ai_temperature ?? 0.7,
    ai_max_tokens: props.bot.ai_max_tokens ?? 1024,
    ai_daily_budget_usd: props.bot.ai_daily_budget_usd ?? 0,
    system_prompt: props.bot.system_prompt || '',
    welcome_message: props.bot.welcome_message || '',
    help_message: props.bot.help_message || '',
    history_limit: props.bot.history_limit ?? 12,
    context_max_chars: props.bot.context_max_chars ?? 24000
  })
  tokenValue.value = ''
  keyValue.value = ''
  clearKey.value = false
  error.value = ''
}

watch(() => props.bot.id, reset, { immediate: true })

onMounted(() => {
  loadCanned()
})

const running = computed(() => props.bot.desired_state === 'running')
const tokenHint = computed(() => props.bot.token_hint || 'No token stored')
const keyHint = computed(() => props.bot.ai_key_hint || 'No API key stored')
const aiReady = computed(() => Boolean(form.ai_base_url.trim() && form.ai_model.trim()))
const contextChars = computed(() => Number(form.context_max_chars) || 0)
const budgetExhausted = computed(() => Boolean(props.bot.ai_budget_exhausted))
const budgetSummary = computed(() => {
  const budget = Number(form.ai_daily_budget_usd) || 0
  const spent = Number(props.bot.ai_spend_today_usd) || 0
  if (budget > 0) {
    return `${formatMoney(spent)} spent today of ${formatMoney(budget)}.`
  }
  return `${formatMoney(spent)} spent today. Set 0 for no limit.`
})

function pickProvider(provider) {
  form.ai_provider = provider
  const defaults = providerDefaults(provider)
  if (defaults.base_url) form.ai_base_url = defaults.base_url
  if (defaults.model) form.ai_model = defaults.model
}

function clamp() {
  form.ai_temperature = Math.min(2, Math.max(0, Number(form.ai_temperature) || 0))
  form.ai_max_tokens = Math.min(32768, Math.max(1, Math.round(Number(form.ai_max_tokens) || 1024)))
  form.ai_daily_budget_usd = Math.min(
    10000,
    Math.max(0, Math.round((Number(form.ai_daily_budget_usd) || 0) * 100) / 100)
  )
  form.history_limit = Math.min(100, Math.max(0, Math.round(Number(form.history_limit) || 0)))
  form.context_max_chars = Math.min(
    200000,
    Math.max(1000, Math.round(Number(form.context_max_chars) || 24000))
  )
}

async function save() {
  if (!form.name.trim()) {
    error.value = 'Bot name cannot be empty.'
    section.value = 'general'
    return
  }
  clamp()
  saving.value = true
  error.value = ''
  try {
    const payload = {
      name: form.name.trim(),
      description: form.description.trim(),
      launch_mode: form.launch_mode,
      ai_provider: form.ai_provider,
      ai_base_url: form.ai_base_url.trim(),
      ai_model: form.ai_model.trim(),
      ai_temperature: form.ai_temperature,
      ai_max_tokens: form.ai_max_tokens,
      ai_daily_budget_usd: form.ai_daily_budget_usd,
      system_prompt: form.system_prompt,
      welcome_message: form.welcome_message,
      help_message: form.help_message,
      history_limit: form.history_limit,
      context_max_chars: form.context_max_chars
    }
    if (tokenValue.value.trim()) payload.token = tokenValue.value.trim()
    if (keyValue.value.trim()) payload.ai_api_key = keyValue.value.trim()
    if (clearKey.value) payload.clear_ai_api_key = true

    const updated = await api.patch(`/api/bots/${props.bot.id}`, payload)
    tokenValue.value = ''
    keyValue.value = ''
    clearKey.value = false
    toast.success('Settings saved')
    emit('saved', updated)
  } catch (err) {
    error.value = err.message
    toast.error(err.message)
  } finally {
    saving.value = false
  }
}

async function loadCanned() {
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/canned`)
    cannedList.value = data.items
  } catch { /* ignore */}
}

async function saveCanned() {
  if (!cannedTitle.value.trim()) return
  cannedBusy.value = true
  try {
    await api.post(`/api/bots/${props.bot.id}/canned`, { title: cannedTitle.value.trim(), text: cannedText.value })
    cannedTitle.value = ''
    cannedText.value = ''
    await loadCanned()
    toast.success('Quick reply saved')
  } catch (err) {
    toast.error(err.message)
  } finally {
    cannedBusy.value = false
  }
}

async function deleteCanned(id) {
  try {
    await api.delete(`/api/bots/${props.bot.id}/canned/${id}`)
    await loadCanned()
    toast.success('Quick reply deleted')
  } catch (err) {
    toast.error(err.message)
  }
}

async function testWebhook() {
  webhookTesting.value = true
  webhookResult.value = ''
  try {
    const data = await api.post(`/api/bots/${props.bot.id}/webhook/test`, {})
    webhookResult.value = '✅ Webhook responded with 200 OK. Your endpoint is reachable.'
    toast.success('Webhook test succeeded')
  } catch (err) {
    webhookResult.value = '❌ ' + err.message
  } finally {
    webhookTesting.value = false
  }
}

async function removeBot() {
  const ok = await confirm.ask({
    title: `Delete “${props.bot.name}”?`,
    message:
      'This permanently removes the bot together with its subscribers, conversations, messages, context files and queue entries. This cannot be undone.',
    confirmLabel: 'Delete bot'
  })
  if (!ok) return
  deleting.value = true
  try {
    await api.delete(`/api/bots/${props.bot.id}`)
    toast.success(`Bot “${props.bot.name}” deleted`)
    emit('deleted')
  } catch (err) {
    toast.error(err.message)
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div>
    <div class="settings-subtabs">
      <button type="button" :class="{ active: section === 'general' }" @click="section = 'general'">
        <Icon name="settings" :size="13" style="margin-right: 4px; vertical-align: -2px" />
        General
      </button>
      <button type="button" :class="{ active: section === 'ai' }" @click="section = 'ai'">
        <Icon name="sparkles" :size="13" style="margin-right: 4px; vertical-align: -2px" />
        AI provider
      </button>
      <button type="button" :class="{ active: section === 'behavior' }" @click="section = 'behavior'">
        <Icon name="message" :size="13" style="margin-right: 4px; vertical-align: -2px" />
        Behavior
      </button>
      <button type="button" :class="{ active: section === 'canned' }" @click="section = 'canned'; loadCanned()">
        <Icon name="zap" :size="13" style="margin-right: 4px; vertical-align: -2px" />
        Quick replies
      </button>
    </div>

    <div v-if="error" class="banner banner--red">
      <Icon name="alert-circle" :size="16" />
      <div class="grow">{{ error }}</div>
    </div>

    <div v-if="running" class="banner banner--blue">
      <Icon name="info" :size="16" />
      <div class="grow">
        <div class="banner-title">This bot is running</div>
        <div class="banner-text">
          Behavior and AI changes apply to the next reply automatically. Token or launch mode
          changes restart the connection.
        </div>
      </div>
    </div>

    <form @submit.prevent="save">
      <div v-show="section === 'general'" class="card">
        <div class="card-header">
          <div>
            <h3>General</h3>
            <div class="sub">Identity, Telegram connection and how updates are delivered</div>
          </div>
          <span v-if="bot.telegram_username" class="badge badge--green">
            <span class="dot"></span> @{{ bot.telegram_username }}
          </span>
          <span v-else class="badge badge--gray">Token not verified</span>
        </div>
        <div class="card-body">
          <div class="form-grid">
            <div class="field">
              <label class="label">Bot name <span class="req">*</span></label>
              <input v-model="form.name" class="input" maxlength="120" placeholder="Support assistant" />
            </div>
            <div class="field">
              <label class="label">Description</label>
              <input
                v-model="form.description"
                class="input"
                maxlength="2000"
                placeholder="What does this bot do?"
              />
            </div>

            <div class="field span-2">
              <label class="label">Telegram bot token</label>
              <div class="input-wrap">
                <input
                  v-model="tokenValue"
                  class="input mono"
                  :type="showToken ? 'text' : 'password'"
                  :placeholder="`Current: ${tokenHint} — leave blank to keep`"
                  autocomplete="off"
                />
                <button
                  type="button"
                  class="input-action"
                  :aria-label="showToken ? 'Hide token' : 'Show token'"
                  @click="showToken = !showToken"
                >
                  <Icon :name="showToken ? 'eye-off' : 'eye'" :size="16" />
                </button>
              </div>
              <div class="hint">
                Replacing the token verifies it with Telegram. The value is encrypted at rest and
                never returned by the API.
              </div>
            </div>

            <div class="field span-2">
              <label class="label">Launch mode</label>
              <div class="option-grid">
                <button
                  type="button"
                  class="option-card"
                  :class="{ active: form.launch_mode === 'polling' }"
                  @click="form.launch_mode = 'polling'"
                >
                  <div class="title"><Icon name="wifi" :size="16" /> Long polling</div>
                  <div class="desc">
                    Outbound-only connection. Works behind NAT and needs no public URL.
                  </div>
                </button>
                <button
                  type="button"
                  class="option-card"
                  :class="{ active: form.launch_mode === 'webhook' }"
                  @click="form.launch_mode = 'webhook'"
                >
                  <div class="title"><Icon name="globe" :size="16" /> Webhook</div>
                  <div class="desc">
                    Instant updates through a public HTTPS endpoint. Requires a public base URL.
                  </div>
                </button>
              </div>
            </div>

            <div v-if="form.launch_mode === 'webhook'" class="field span-2">
              <label class="label">Webhook endpoint</label>
              <CopyField :value="bot.webhook_url || 'Set a public base URL in Settings first'" />
              <div class="hint">
                The worker registers this URL automatically. Use the Overview tab to re-register it
                manually.
              </div>
              <button
                v-if="bot.webhook_url"
                class="btn btn-secondary btn-sm mt-8"
                type="button"
                :disabled="webhookTesting"
                @click="testWebhook"
              >
                <span v-if="webhookTesting" class="spinner" style="width: 13px; height: 13px"></span>
                <Icon v-else name="zap" :size="13" />
                {{ webhookTesting ? 'Testing…' : 'Send test update' }}
              </button>
              <div v-if="webhookResult" class="tiny mt-8" :style="{ color: webhookResult.startsWith('✅') ? 'var(--green)' : 'var(--red)' }">
                {{ webhookResult }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-show="section === 'ai'" class="card">
        <div class="card-header">
          <div>
            <h3>AI provider</h3>
            <div class="sub">OpenAI-compatible endpoints, OpenRouter, Ollama or Anthropic</div>
          </div>
          <span class="badge" :class="aiReady ? 'badge--green' : 'badge--amber'">
            <span class="dot"></span>
            {{ aiReady ? 'Configured' : 'Incomplete' }}
          </span>
        </div>
        <div class="card-body">
          <div class="field">
            <label class="label">Provider</label>
            <div class="flex gap-6 wrap">
              <button
                v-for="provider in providers"
                :key="provider"
                type="button"
                class="chip"
                :class="{ active: form.ai_provider === provider }"
                @click="pickProvider(provider)"
              >
                {{ providerLabel(provider) }}
              </button>
            </div>
            <div class="hint">
              Picking a provider fills in sensible defaults. You can override both fields for any
              compatible gateway.
            </div>
          </div>

          <div class="form-grid mt-16">
            <div class="field">
              <label class="label">Model</label>
              <input v-model="form.ai_model" class="input mono" placeholder="gpt-4o-mini" />
            </div>
            <div class="field">
              <label class="label">API key</label>
              <div class="input-wrap">
                <input
                  v-model="keyValue"
                  class="input mono"
                  :type="showKey ? 'text' : 'password'"
                  :placeholder="`Current: ${keyHint} — leave blank to keep`"
                  autocomplete="off"
                />
                <button
                  type="button"
                  class="input-action"
                  :aria-label="showKey ? 'Hide key' : 'Show key'"
                  @click="showKey = !showKey"
                >
                  <Icon :name="showKey ? 'eye-off' : 'eye'" :size="16" />
                </button>
              </div>
            </div>
            <div class="field span-2">
              <label class="label">Base URL</label>
              <input
                v-model="form.ai_base_url"
                class="input mono"
                placeholder="https://api.openai.com/v1"
              />
              <div class="hint">
                Examples: <span class="inline-code">https://api.openai.com/v1</span>,
                <span class="inline-code">https://openrouter.ai/api/v1</span>,
                <span class="inline-code">http://localhost:11434/v1</span>.
              </div>
            </div>
            <div class="field">
              <label class="label">Temperature</label>
              <div class="range-row">
                <input
                  v-model.number="form.ai_temperature"
                  class="range"
                  type="range"
                  min="0"
                  max="2"
                  step="0.1"
                />
                <span class="range-value">{{ Number(form.ai_temperature).toFixed(1) }}</span>
              </div>
              <div class="hint">Lower is more focused, higher is more creative.</div>
            </div>
            <div class="field">
              <label class="label">Max reply tokens</label>
              <input v-model.number="form.ai_max_tokens" class="input" type="number" min="1" max="32768" />
              <div class="hint">Upper bound for each generated answer.</div>
            </div>
            <div class="field span-2">
              <label class="label">Daily AI budget (USD)</label>
              <input
                v-model.number="form.ai_daily_budget_usd"
                class="input"
                type="number"
                min="0"
                max="10000"
                step="0.01"
                style="max-width: 190px"
              />
              <div class="hint">
                {{ budgetSummary }} When the budget is exhausted, new messages stay in the
                manual reply queue instead of calling the AI provider.
              </div>
            </div>
          </div>

          <div v-if="budgetExhausted" class="banner banner--amber mt-16" style="margin-bottom: 0">
            <Icon name="alert-triangle" :size="16" />
            <div class="grow">
              <div class="banner-title">Daily AI budget reached</div>
              <div class="banner-text">
                {{ formatMoney(bot.ai_spend_today_usd) }} of
                {{ formatMoney(bot.ai_daily_budget_usd) }} used today. Raise the limit, wait for
                the daily reset, or reply manually from the Chats tab.
              </div>
            </div>
          </div>

          <label v-if="bot.has_ai_key" class="checkbox mt-16">
            <input v-model="clearKey" type="checkbox" />
            Remove the stored API key
          </label>

          <div v-if="!aiReady" class="section-note flex gap-6 mt-16">
            <Icon name="alert-triangle" :size="14" />
            <span>
              Without a model and base URL, incoming messages are flagged for a manual reply
              instead of being sent to an AI provider.
            </span>
          </div>
        </div>
      </div>

      <div v-show="section === 'canned'" class="card">
        <div class="card-header">
          <div>
            <h3>Quick replies</h3>
            <div class="sub">Reusable templates to answer common questions in one click</div>
          </div>
          <span class="badge" :class="cannedList.length ? 'badge--green' : 'badge--gray'">
            <span class="dot"></span> {{ cannedList.length }} saved
          </span>
        </div>
        <div class="card-body">
          <div class="field">
            <label class="label">New quick reply</label>
            <input
              v-model="cannedTitle"
              class="input"
              style="margin-bottom: 8px"
              placeholder="Title (e.g. Refund info, Opening hours)"
            />
            <textarea
              v-model="cannedText"
              class="textarea"
              rows="3"
              placeholder="Response text…"
            ></textarea>
            <div class="hint">
              Saved here as templates. Use them from the Chats tab to send a reply to any
              conversation instantly.
            </div>
            <button
              class="btn btn-primary btn-sm mt-8"
              type="button"
              :disabled="!cannedTitle.trim() || cannedBusy"
              @click="saveCanned"
            >
              <span v-if="cannedBusy" class="spinner"></span>
              <Icon v-else name="plus" :size="14" />
              Save quick reply
            </button>
          </div>

          <hr style="border: none; border-top: 1px solid var(--border); margin: 18px 0" />

          <div class="field">
            <label class="label">Saved quick replies</label>
            <div v-if="cannedList.length" style="display: flex; flex-direction: column; gap: 8px">
              <div
                v-for="item in cannedList"
                :key="item.id"
                style="padding: 12px 14px; border: 1px solid var(--border); border-radius: 8px; display: flex; justify-content: space-between; align-items: flex-start; gap: 12px"
              >
                <div style="min-width: 0">
                  <div class="strong">{{ item.title }}</div>
                  <div class="tiny muted truncate mt-4">{{ item.text || '(empty)' }}</div>
                </div>
                <button
                  class="btn btn-ghost btn-icon btn-sm"
                  type="button"
                  :title="'Delete'"
                  @click="deleteCanned(item.id)"
                >
                  <Icon name="trash" :size="13" />
                </button>
              </div>
            </div>
            <div v-else class="tiny muted">No quick replies yet. Create one above.</div>
          </div>
        </div>
      </div>

      <div v-show="section === 'behavior'" class="card">
        <div class="card-header">
          <div>
            <h3>Behavior</h3>
            <div class="sub">How the assistant introduces itself and builds its replies</div>
          </div>
        </div>
        <div class="card-body">
          <div class="field">
            <label class="label">System prompt</label>
            <textarea
              v-model="form.system_prompt"
              class="textarea"
              rows="7"
              maxlength="20000"
              placeholder="You are a helpful assistant for ..."
            ></textarea>
            <div class="hint">
              Persona and rules for the model. Context files are appended automatically below this
              prompt.
            </div>
          </div>

          <div class="form-grid mt-16">
            <div class="field">
              <label class="label">Welcome message (/start)</label>
              <textarea
                v-model="form.welcome_message"
                class="textarea"
                rows="3"
                maxlength="4000"
              ></textarea>
            </div>
            <div class="field">
              <label class="label">Help message (/help)</label>
              <textarea v-model="form.help_message" class="textarea" rows="3" maxlength="4000"></textarea>
            </div>
          </div>

          <div class="form-grid mt-16">
            <div class="field">
              <label class="label">History window</label>
              <input
                v-model.number="form.history_limit"
                class="input"
                type="number"
                min="0"
                max="100"
              />
              <div class="hint">
                Number of previous messages sent with each request. 0 disables memory.
              </div>
            </div>
            <div class="field">
              <label class="label">Context limit (characters)</label>
              <input
                v-model.number="form.context_max_chars"
                class="input"
                type="number"
                min="1000"
                max="200000"
                step="1000"
              />
              <div class="hint">
                Context files are truncated at {{ contextChars.toLocaleString() }} characters per
                reply.
              </div>
            </div>
          </div>

          <div class="section-note flex gap-6 mt-16">
            <Icon name="info" :size="14" />
            <span>
              Commands are handled without calling the AI: <span class="inline-code">/start</span>,
              <span class="inline-code">/help</span> and <span class="inline-code">/reset</span>.
            </span>
          </div>
        </div>
      </div>

      <div class="settings-actions">
        <button class="btn btn-secondary" type="button" :disabled="saving" @click="reset">
          Reset changes
        </button>
        <button class="btn btn-primary" type="submit" :disabled="saving">
          <span v-if="saving" class="spinner"></span>
          <Icon v-else name="check" :size="16" />
          {{ saving ? 'Saving…' : 'Save settings' }}
        </button>
      </div>
    </form>

    <div class="card mt-24">
      <div class="card-header">
        <div>
          <h3 style="color: var(--red)">Danger zone</h3>
          <div class="sub">Irreversible actions for this bot</div>
        </div>
      </div>
      <div class="card-body flex between gap-12 wrap">
        <div>
          <div class="strong">Delete this bot</div>
          <div class="tiny muted mt-4">
            Removes the bot, its chats, messages, context files and pending queue entries.
          </div>
        </div>
        <button class="btn btn-danger" type="button" :disabled="deleting" @click="removeBot">
          <span v-if="deleting" class="spinner"></span>
          <Icon v-else name="trash" :size="15" />
          {{ deleting ? 'Deleting…' : 'Delete bot' }}
        </button>
      </div>
    </div>
  </div>
</template>
