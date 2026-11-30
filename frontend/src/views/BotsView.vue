<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Avatar from '../components/Avatar.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Modal from '../components/Modal.vue'
import EmptyState from '../components/EmptyState.vue'
import { api } from '../lib/api'
import {
  formatNumber,
  providerDefaults,
  providerLabel,
  relativeTime
} from '../lib/format'
import { useToastStore } from '../stores/toast'
import { useSystemStore } from '../stores/system'

const route = useRoute()
const router = useRouter()
const toast = useToastStore()
const system = useSystemStore()

const bots = ref([])
const loading = ref(true)
const search = ref('')
const filter = ref('all')
const busyBot = ref(null)
const createOpen = ref(false)
const creating = ref(false)
const createError = ref('')
const showToken = ref(false)
let searchTimer = null

const form = reactive({
  name: '',
  token: '',
  launch_mode: 'polling',
  description: '',
  ai_provider: 'openai',
  ai_base_url: 'https://api.openai.com/v1',
  ai_model: 'gpt-4o-mini',
  ai_api_key: ''
})

const providers = ['openai', 'openrouter', 'ollama', 'anthropic', 'custom']

const counts = computed(() => {
  const result = { all: bots.value.length, running: 0, stopped: 0, error: 0 }
  bots.value.forEach((bot) => {
    if (bot.status === 'running' || bot.status === 'starting') result.running += 1
    else if (bot.status === 'error') result.error += 1
    else result.stopped += 1
  })
  return result
})

const visibleBots = computed(() => {
  if (filter.value === 'running') {
    return bots.value.filter((bot) => ['running', 'starting'].includes(bot.status))
  }
  if (filter.value === 'stopped') {
    return bots.value.filter((bot) => !['running', 'starting', 'error'].includes(bot.status))
  }
  if (filter.value === 'error') return bots.value.filter((bot) => bot.status === 'error')
  return bots.value
})

const publicBase = computed(() => system.settings?.public_base_url || '')
const canCreate = computed(() => form.name.trim() && form.token.trim())

async function load() {
  loading.value = true
  try {
    const query = search.value.trim() ? `?search=${encodeURIComponent(search.value.trim())}` : ''
    const data = await api.get(`/api/bots${query}`)
    bots.value = data.items
  } catch (err) {
    toast.error(err.message)
  } finally {
    loading.value = false
  }
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(load, 300)
}

function openCreate() {
  createError.value = ''
  showToken.value = false
  Object.assign(form, {
    name: '',
    token: '',
    launch_mode: 'polling',
    description: '',
    ai_provider: 'openai',
    ai_base_url: 'https://api.openai.com/v1',
    ai_model: 'gpt-4o-mini',
    ai_api_key: ''
  })
  createOpen.value = true
}

function closeCreate() {
  createOpen.value = false
  if (route.query.create) {
    const query = { ...route.query }
    delete query.create
    router.replace({ query })
  }
}

function pickProvider(provider) {
  form.ai_provider = provider
  const defaults = providerDefaults(provider)
  form.ai_base_url = defaults.base_url
  form.ai_model = defaults.model
}

async function createBot() {
  if (!canCreate.value) return
  creating.value = true
  createError.value = ''
  try {
    const bot = await api.post('/api/bots', {
      name: form.name.trim(),
      token: form.token.trim(),
      launch_mode: form.launch_mode,
      description: form.description.trim(),
      ai_provider: form.ai_provider,
      ai_base_url: form.ai_base_url.trim(),
      ai_model: form.ai_model.trim(),
      ai_api_key: form.ai_api_key,
      system_prompt: 'You are a helpful assistant. Answer clearly and concisely.'
    })
    toast.success(`Bot "${bot.name}" created`)
    createOpen.value = false
    system.refresh(true)
    router.push({ path: `/bots/${bot.id}`, query: { tab: 'settings' } })
  } catch (err) {
    createError.value = err.message
  } finally {
    creating.value = false
  }
}

async function toggleBot(bot) {
  busyBot.value = bot.id
  try {
    const action = bot.desired_state === 'running' ? 'stop' : 'start'
    const updated = await api.post(`/api/bots/${bot.id}/${action}`)
    const index = bots.value.findIndex((item) => item.id === bot.id)
    if (index !== -1) bots.value[index] = { ...bots.value[index], ...updated }
    toast.success(action === 'start' ? `Starting ${bot.name}` : `Stopped ${bot.name}`)
    system.refresh(true)
  } catch (err) {
    toast.error(err.message)
  } finally {
    busyBot.value = null
  }
}

watch(
  () => route.query.create,
  (value) => {
    if (value === '1' && !createOpen.value) openCreate()
  },
  { immediate: true }
)

watch(
  () => form.launch_mode,
  () => {
    createError.value = ''
  }
)

onMounted(() => {
  load()
  system.refresh()
})

onUnmounted(() => {
  if (searchTimer) window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Bots</h1>
        <p class="page-subtitle">
          {{ bots.length }} bot{{ bots.length === 1 ? '' : 's' }} in this workspace.
          Start, stop and configure each assistant.
        </p>
      </div>
      <div class="page-actions">
        <button class="btn btn-primary" type="button" @click="openCreate">
          <Icon name="plus" :size="16" />
          New bot
        </button>
      </div>
    </div>

    <div class="filter-bar mb-16">
      <div class="search-box">
        <Icon name="search" :size="15" />
        <input
          v-model="search"
          class="input"
          placeholder="Search by name, username or description"
          @input="onSearch"
        />
      </div>
      <div class="segmented">
        <button type="button" :class="{ active: filter === 'all' }" @click="filter = 'all'">
          All <span class="muted">{{ counts.all }}</span>
        </button>
        <button type="button" :class="{ active: filter === 'running' }" @click="filter = 'running'">
          Running <span class="muted">{{ counts.running }}</span>
        </button>
        <button type="button" :class="{ active: filter === 'stopped' }" @click="filter = 'stopped'">
          Stopped <span class="muted">{{ counts.stopped }}</span>
        </button>
        <button
          v-if="counts.error"
          type="button"
          :class="{ active: filter === 'error' }"
          @click="filter = 'error'"
        >
          Errors <span class="muted">{{ counts.error }}</span>
        </button>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" :disabled="loading" @click="load">
        <Icon name="refresh" :size="14" />
        Refresh
      </button>
    </div>

    <div v-if="loading" class="bots-grid">
      <div v-for="i in 3" :key="i" class="card card-body">
        <div class="skeleton" style="height: 110px"></div>
      </div>
    </div>

    <EmptyState
      v-else-if="!visibleBots.length && !search"
      icon="bot"
      title="Create your first bot"
      text="Connect a Telegram bot token, choose how it receives updates and give it an AI brain."
    >
      <button class="btn btn-primary" type="button" @click="openCreate">
        <Icon name="plus" :size="16" />
        New bot
      </button>
    </EmptyState>

    <div v-else-if="!visibleBots.length" class="card">
      <EmptyState
        icon="search"
        title="No bots match your filters"
        text="Try another search query or clear the status filter."
      >
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          @click="
            search = '';
            filter = 'all';
            load();
          "
        >
          Clear filters
        </button>
      </EmptyState>
    </div>

    <div v-else class="bots-grid">
      <article v-for="bot in visibleBots" :key="bot.id" class="bot-card">
        <div class="bot-card-top">
          <Avatar :name="bot.name" size="lg" />
          <div class="grow">
            <div class="flex gap-6 wrap">
              <RouterLink :to="`/bots/${bot.id}`" class="bot-card-title">
                {{ bot.name }}
              </RouterLink>
              <StatusBadge :status="bot.status" />
            </div>
            <div class="bot-card-handle">
              {{ bot.telegram_username ? `@${bot.telegram_username}` : 'Telegram token not verified' }}
            </div>
          </div>
          <RouterLink
            :to="`/bots/${bot.id}`"
            class="btn btn-ghost btn-icon btn-sm"
            title="Open bot"
          >
            <Icon name="arrow-up-right" :size="15" />
          </RouterLink>
        </div>

        <p class="bot-card-desc">
          {{ bot.description || 'No description yet. Open the bot to add context and tune the AI.' }}
        </p>

        <div class="bot-meta-chips">
          <span class="mini-chip">
            <Icon :name="bot.launch_mode === 'webhook' ? 'globe' : 'wifi'" :size="11" />
            {{ bot.launch_mode === 'webhook' ? 'Webhook' : 'Long polling' }}
          </span>
          <span class="mini-chip">
            <Icon name="sparkles" :size="11" />
            {{ bot.ai_model || 'AI not configured' }}
          </span>
          <span v-if="bot.ai_configured" class="mini-chip" style="background: var(--green-soft); color: var(--green)">
            <Icon name="check" :size="11" /> AI ready
          </span>
          <span v-else class="mini-chip" style="background: var(--amber-soft); color: var(--amber)">
            <Icon name="alert-triangle" :size="11" /> AI missing
          </span>
        </div>

        <div class="bot-card-stats">
          <div class="bot-card-stat">
            <div class="v">{{ formatNumber(bot.subscribers || 0) }}</div>
            <div class="k">Subscribers</div>
          </div>
          <div class="bot-card-stat">
            <div class="v">{{ formatNumber(bot.messages_today || 0) }}</div>
            <div class="k">Today</div>
          </div>
          <div class="bot-card-stat">
            <div class="v" :style="bot.unanswered ? 'color: var(--amber)' : ''">
              {{ formatNumber(bot.unanswered || 0) }}
            </div>
            <div class="k">Waiting</div>
          </div>
        </div>

        <div v-if="bot.status === 'error' && bot.status_message" class="section-note flex gap-6">
          <Icon name="alert-circle" :size="14" style="color: var(--red)" />
          <span class="truncate">{{ bot.status_message }}</span>
        </div>

        <div class="bot-card-foot">
          <span class="hint">
            {{
              bot.last_activity_at
                ? `Active ${relativeTime(bot.last_activity_at)}`
                : 'No activity yet'
            }}
          </span>
          <div class="flex gap-6">
            <button
              v-if="bot.desired_state === 'running'"
              class="btn btn-secondary btn-sm"
              type="button"
              :disabled="busyBot === bot.id"
              @click="toggleBot(bot)"
            >
              <span v-if="busyBot === bot.id" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="stop" :size="13" />
              Stop
            </button>
            <button
              v-else
              class="btn btn-success btn-sm"
              type="button"
              :disabled="busyBot === bot.id"
              @click="toggleBot(bot)"
            >
              <span v-if="busyBot === bot.id" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="play" :size="13" />
              Start
            </button>
            <RouterLink :to="`/bots/${bot.id}?tab=chats`" class="btn btn-secondary btn-sm">
              <Icon name="message" :size="13" />
              Chats
              <span v-if="bot.unanswered" class="badge badge--amber" style="height: 18px; padding: 0 6px">
                {{ bot.unanswered }}
              </span>
            </RouterLink>
          </div>
        </div>
      </article>
    </div>

    <Modal
      v-model="createOpen"
      title="Create a Telegram bot"
      subtitle="Connect a bot token and choose how updates are delivered. AI settings can be tuned after creation."
      size="lg"
      @update:model-value="!$event && closeCreate()"
    >
      <div class="form-grid">
        <div class="field span-2">
          <label class="label">Bot name <span class="req">*</span></label>
          <input v-model="form.name" class="input" placeholder="Support assistant" maxlength="120" />
        </div>

        <div class="field span-2">
          <label class="label">Telegram bot token <span class="req">*</span></label>
          <div class="input-wrap">
            <input
              v-model="form.token"
              class="input mono"
              :type="showToken ? 'text' : 'password'"
              placeholder="123456789:AA…"
              autocomplete="off"
            />
            <button
              type="button"
              class="input-action"
              @click="showToken = !showToken"
              :aria-label="showToken ? 'Hide token' : 'Show token'"
            >
              <Icon :name="showToken ? 'eye-off' : 'eye'" :size="16" />
            </button>
          </div>
          <div class="hint">
            Get it from <span class="inline-code">@BotFather</span> in Telegram. The token is
            encrypted before it is stored.
          </div>
        </div>

        <div class="field span-2">
          <label class="label">How should the bot receive messages?</label>
          <div class="option-grid">
            <button
              type="button"
              class="option-card"
              :class="{ active: form.launch_mode === 'polling' }"
              @click="form.launch_mode = 'polling'"
            >
              <div class="title"><Icon name="wifi" :size="16" /> Long polling</div>
              <div class="desc">
                Works anywhere with an outbound connection. No public URL or HTTPS required.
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
                Instant delivery through your public HTTPS endpoint. Requires a public base URL.
              </div>
            </button>
          </div>
          <div v-if="form.launch_mode === 'webhook' && !publicBase" class="banner banner--amber mt-8" style="margin-bottom: 0">
            <Icon name="alert-triangle" :size="15" />
            <div class="grow">
              <div class="banner-title">Public base URL is not set</div>
              <div class="banner-text">
                Configure it in Settings before starting a webhook bot.
              </div>
            </div>
          </div>
        </div>

        <div class="field span-2">
          <label class="label">Description <span class="muted">(optional)</span></label>
          <input
            v-model="form.description"
            class="input"
            placeholder="What does this bot do?"
            maxlength="2000"
          />
        </div>

        <div class="span-2">
          <div class="divider" style="margin: 4px 0 14px"></div>
          <div class="form-section-title">AI provider <span style="text-transform: none; letter-spacing: 0">(optional)</span></div>
          <div class="flex gap-6 wrap mb-16">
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
          <div class="form-grid">
            <div class="field">
              <label class="label">Model</label>
              <input v-model="form.ai_model" class="input mono" placeholder="gpt-4o-mini" />
            </div>
            <div class="field">
              <label class="label">API key</label>
              <input
                v-model="form.ai_api_key"
                class="input mono"
                type="password"
                placeholder="sk-… (optional for local models)"
                autocomplete="off"
              />
            </div>
            <div class="field span-2">
              <label class="label">Base URL</label>
              <input
                v-model="form.ai_base_url"
                class="input mono"
                placeholder="https://api.openai.com/v1"
              />
              <div class="hint">
                Any OpenAI-compatible endpoint works. You can also use Anthropic, OpenRouter or a
                local Ollama server.
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="createError" class="banner banner--red mt-16" style="margin-bottom: 0">
        <Icon name="alert-circle" :size="16" />
        <div class="grow">{{ createError }}</div>
      </div>

      <template #footer>
        <button class="btn btn-secondary" type="button" :disabled="creating" @click="closeCreate">
          Cancel
        </button>
        <button
          class="btn btn-primary"
          type="button"
          :disabled="!canCreate || creating"
          @click="createBot"
        >
          <span v-if="creating" class="spinner"></span>
          <Icon v-else name="plus" :size="16" />
          {{ creating ? 'Creating…' : 'Create bot' }}
        </button>
      </template>
    </Modal>
  </div>
</template>
