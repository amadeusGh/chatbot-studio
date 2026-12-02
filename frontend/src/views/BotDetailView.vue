<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Avatar from '../components/Avatar.vue'
import StatusBadge from '../components/StatusBadge.vue'
import EmptyState from '../components/EmptyState.vue'
import BotOverviewTab from '../components/bot/BotOverviewTab.vue'
import BotSettingsTab from '../components/bot/BotSettingsTab.vue'
import BotContextTab from '../components/bot/BotContextTab.vue'
import BotChatsTab from '../components/bot/BotChatsTab.vue'
import BotLogsTab from '../components/bot/BotLogsTab.vue'
import { api } from '../lib/api'
import { formatNumber, providerLabel, relativeTime } from '../lib/format'
import { useToastStore } from '../stores/toast'
import { useSystemStore } from '../stores/system'

const route = useRoute()
const router = useRouter()
const toast = useToastStore()
const system = useSystemStore()

const bot = ref(null)
const stats = ref(null)
const loading = ref(true)
const error = ref('')
const busy = ref('')
let pollTimer = null

const TAB_KEYS = ['overview', 'settings', 'context', 'chats', 'logs']

const activeTab = computed(() => {
  const tab = String(route.query.tab || 'overview')
  return TAB_KEYS.includes(tab) ? tab : 'overview'
})

const tabs = computed(() => [
  { key: 'overview', label: 'Overview', icon: 'dashboard' },
  { key: 'settings', label: 'Settings', icon: 'settings' },
  {
    key: 'context',
    label: 'Context',
    icon: 'book',
    count: stats.value?.context_files ?? bot.value?.context_files ?? null
  },
  {
    key: 'chats',
    label: 'Chats',
    icon: 'message',
    count: bot.value?.unanswered || null,
    alert: Boolean(bot.value?.unanswered)
  },
  { key: 'logs', label: 'Logs', icon: 'activity' }
])

const running = computed(() => bot.value?.desired_state === 'running')
const statusMessage = computed(() => bot.value?.status_message || '')
const unanswered = computed(() => bot.value?.unanswered || 0)

async function loadAll({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    const id = route.params.id
    const [botData, statsData] = await Promise.all([
      api.get(`/api/bots/${id}`),
      api.get(`/api/bots/${id}/stats`).catch(() => null)
    ])
    bot.value = botData
    if (statsData) stats.value = statsData
    error.value = ''
  } catch (err) {
    error.value = err.message
    if (!silent) toast.error(err.message)
  } finally {
    if (!silent) loading.value = false
  }
}

function setTab(tab) {
  if (!TAB_KEYS.includes(tab) || tab === activeTab.value) return
  const query = { ...route.query, tab }
  if (tab !== 'chats') {
    delete query.conversation
    delete query.filter
  }
  router.replace({ query })
}

async function toggleBot() {
  if (!bot.value) return
  const action = running.value ? 'stop' : 'start'
  busy.value = action
  try {
    const updated = await api.post(`/api/bots/${bot.value.id}/${action}`)
    bot.value = updated
    toast.success(action === 'start' ? `Starting ${updated.name}` : `Stopped ${updated.name}`)
    system.refresh(true)
    loadAll({ silent: true })
  } catch (err) {
    toast.error(err.message)
  } finally {
    busy.value = ''
  }
}

async function restartBot() {
  if (!bot.value) return
  busy.value = 'restart'
  try {
    const updated = await api.post(`/api/bots/${bot.value.id}/restart`)
    bot.value = updated
    toast.success(`Restarting ${updated.name}`)
    system.refresh(true)
    loadAll({ silent: true })
  } catch (err) {
    toast.error(err.message)
  } finally {
    busy.value = ''
  }
}

function onSaved(updated) {
  bot.value = updated
  loadAll({ silent: true })
  system.refresh(true)
}

function onChanged() {
  loadAll({ silent: true })
  system.refresh(true)
}

function onDeleted() {
  system.refresh(true)
  router.push('/bots')
}

watch(
  () => route.params.id,
  () => {
    bot.value = null
    stats.value = null
    loadAll()
  }
)

watch(
  () => route.query.tab,
  (tab) => {
    if (tab && !TAB_KEYS.includes(String(tab))) {
      router.replace({ query: { ...route.query, tab: 'overview' } })
    }
  }
)

onMounted(() => {
  loadAll()
  pollTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') loadAll({ silent: true })
  }, 15000)
})

onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
})
</script>

<template>
  <div class="page">
    <RouterLink to="/bots" class="back-link">
      <Icon name="arrow-left" :size="14" />
      All bots
    </RouterLink>

    <div v-if="loading && !bot">
      <div class="skeleton" style="height: 92px; margin-bottom: 18px"></div>
      <div class="skeleton" style="height: 320px"></div>
    </div>

    <div v-else-if="error && !bot" class="card">
      <EmptyState
        icon="alert-circle"
        title="Could not load this bot"
        :text="error || 'The bot may have been deleted.'"
      >
        <div class="flex gap-8">
          <button class="btn btn-secondary btn-sm" type="button" @click="loadAll()">Try again</button>
          <RouterLink to="/bots" class="btn btn-primary btn-sm">Back to bots</RouterLink>
        </div>
      </EmptyState>
    </div>

    <template v-else-if="bot">
      <div class="bot-head">
        <Avatar :name="bot.name" size="lg" />
        <div class="grow">
          <div class="bot-head-title">
            <h1>{{ bot.name }}</h1>
            <StatusBadge :status="bot.status" />
            <span v-if="bot.launch_mode === 'webhook'" class="badge badge--outline">
              <Icon name="globe" :size="11" /> Webhook
            </span>
            <span v-else class="badge badge--outline">
              <Icon name="wifi" :size="11" /> Long polling
            </span>
          </div>
          <div class="bot-head-sub">
            <span v-if="bot.telegram_username">@{{ bot.telegram_username }}</span>
            <span v-else>Telegram token not verified</span>
            <span class="muted">·</span>
            <span>{{ providerLabel(bot.ai_provider) }} · {{ bot.ai_model || 'model not set' }}</span>
            <span class="muted">·</span>
            <span>{{ formatNumber(bot.subscribers || 0) }} subscribers</span>
            <span v-if="bot.last_activity_at" class="muted">·</span>
            <span v-if="bot.last_activity_at">Active {{ relativeTime(bot.last_activity_at) }}</span>
          </div>
          <div v-if="statusMessage" class="tiny muted mt-4" style="max-width: 760px">
            {{ statusMessage }}
          </div>
        </div>
        <div class="bot-head-actions">
          <RouterLink :to="`/broadcasts?bot=${bot.id}`" class="btn btn-secondary">
            <Icon name="megaphone" :size="15" />
            Broadcast
          </RouterLink>
          <button
            class="btn btn-secondary"
            type="button"
            :disabled="Boolean(busy)"
            @click="restartBot"
          >
            <span v-if="busy === 'restart'" class="spinner" style="width: 14px; height: 14px"></span>
            <Icon v-else name="restart" :size="15" />
            Restart
          </button>
          <button
            v-if="running"
            class="btn btn-danger"
            type="button"
            :disabled="Boolean(busy)"
            @click="toggleBot"
          >
            <span v-if="busy === 'stop'" class="spinner" style="width: 14px; height: 14px"></span>
            <Icon v-else name="stop" :size="15" />
            Stop
          </button>
          <button
            v-else
            class="btn btn-success"
            type="button"
            :disabled="Boolean(busy)"
            @click="toggleBot"
          >
            <span v-if="busy === 'start'" class="spinner" style="width: 14px; height: 14px"></span>
            <Icon v-else name="play" :size="15" />
            Start
          </button>
          <button class="btn btn-primary" type="button" @click="setTab('chats')">
            <Icon name="message" :size="15" />
            Chats
            <span v-if="unanswered" class="badge badge--amber" style="height: 18px; padding: 0 6px">
              {{ unanswered }}
            </span>
          </button>
        </div>
      </div>

      <div class="tabs mt-16">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          class="tab"
          :class="{ active: activeTab === tab.key }"
          @click="setTab(tab.key)"
        >
          <Icon :name="tab.icon" :size="15" />
          {{ tab.label }}
          <span
            v-if="tab.count"
            class="tab-count"
            :style="tab.alert ? 'background: var(--amber-soft); color: var(--amber)' : ''"
          >
            {{ tab.count }}
          </span>
        </button>
      </div>

      <div v-if="error" class="banner banner--red">
        <Icon name="alert-circle" :size="16" />
        <div class="grow">
          <div class="banner-title">Could not refresh the latest data</div>
          <div class="banner-text">{{ error }}</div>
        </div>
        <div class="banner-actions">
          <button class="btn btn-sm btn-secondary" type="button" @click="loadAll()">Retry</button>
        </div>
      </div>

      <BotOverviewTab
        v-if="activeTab === 'overview'"
        :bot="bot"
        :stats="stats"
        @refresh="loadAll()"
        @open-tab="setTab"
      />
      <BotSettingsTab
        v-else-if="activeTab === 'settings'"
        :bot="bot"
        @saved="onSaved"
        @deleted="onDeleted"
      />
      <BotContextTab
        v-else-if="activeTab === 'context'"
        :bot="bot"
        @changed="onChanged"
      />
      <BotChatsTab
        v-else-if="activeTab === 'chats'"
        :bot="bot"
        @changed="onChanged"
      />
      <BotLogsTab v-else-if="activeTab === 'logs'" :bot="bot" />
    </template>
  </div>
</template>
