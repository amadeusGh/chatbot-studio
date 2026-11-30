<script setup>
import { computed, ref } from 'vue'
import Icon from '../Icon.vue'
import StatCard from '../StatCard.vue'
import ActivityChart from '../ActivityChart.vue'
import CopyField from '../CopyField.vue'
import LogFeed from '../LogFeed.vue'
import { api } from '../../lib/api'
import { formatDuration, formatNumber, relativeTime, providerLabel } from '../../lib/format'
import { useToastStore } from '../../stores/toast'

const props = defineProps({
  bot: { type: Object, required: true },
  stats: { type: Object, default: null }
})
const emit = defineEmits(['refresh', 'open-tab'])
const toast = useToastStore()

const telegramLoading = ref(false)
const telegramResult = ref(null)
const aiLoading = ref(false)
const aiResult = ref(null)
const aiError = ref('')
const aiPrompt = ref('Say hello in one short sentence and confirm you are ready.')
const webhookLoading = ref(false)

const counts = computed(() => props.stats?.counts || {})
const series = computed(() => props.stats?.series || [])
const aiStats = computed(() => props.stats?.ai || {})
const outbox = computed(() => props.stats?.outbox || {})
const runtime = computed(() => props.bot.runtime || {})
const webhookUrl = computed(() => props.bot.webhook_url || '')

async function testTelegram() {
  telegramLoading.value = true
  telegramResult.value = null
  try {
    telegramResult.value = await api.post(`/api/bots/${props.bot.id}/test-telegram`, {})
    toast.success(`Telegram connection OK — @${telegramResult.value.username}`)
    emit('refresh')
  } catch (err) {
    telegramResult.value = { error: err.message }
    toast.error(err.message)
  } finally {
    telegramLoading.value = false
  }
}

async function testAi() {
  aiLoading.value = true
  aiResult.value = null
  aiError.value = ''
  try {
    aiResult.value = await api.post(`/api/bots/${props.bot.id}/test-ai`, {
      prompt: aiPrompt.value
    })
  } catch (err) {
    aiError.value = err.message
  } finally {
    aiLoading.value = false
  }
}

async function syncWebhook() {
  webhookLoading.value = true
  try {
    const result = await api.post(`/api/bots/${props.bot.id}/webhook/sync`, {})
    toast.success('Webhook registered')
    aiResult.value = null
    emit('refresh')
    return result
  } catch (err) {
    toast.error(err.message)
  } finally {
    webhookLoading.value = false
  }
}
</script>

<template>
  <div>
    <div v-if="bot.status === 'error' && bot.status_message" class="banner banner--red">
      <Icon name="alert-circle" :size="17" />
      <div class="grow">
        <div class="banner-title">The bot needs attention</div>
        <div class="banner-text">{{ bot.status_message }}</div>
      </div>
      <div class="banner-actions">
        <button class="btn btn-sm btn-secondary" type="button" @click="emit('open-tab', 'settings')">
          Open settings
        </button>
      </div>
    </div>

    <div class="stat-grid">
      <StatCard
        label="Subscribers"
        :value="formatNumber(counts.subscribers || 0)"
        icon="users"
        tone="blue"
        :hint="`${formatNumber(counts.conversations || 0)} conversations`"
      />
      <StatCard
        label="Messages"
        :value="formatNumber(counts.messages || 0)"
        icon="message"
        tone="indigo"
        :hint="`${formatNumber(counts.messages_today || 0)} today`"
      />
      <StatCard
        label="Waiting for reply"
        :value="formatNumber(counts.unanswered || 0)"
        icon="inbox"
        tone="amber"
        :hint="counts.unanswered ? 'Open chats to respond' : 'Everything answered'"
      />
      <StatCard
        label="AI success rate"
        :value="aiStats.success_rate === null || aiStats.success_rate === undefined ? '—' : `${aiStats.success_rate}%`"
        icon="sparkles"
        tone="green"
        :hint="`${formatNumber(aiStats.done || 0)} replies · ${formatDuration(aiStats.avg_latency_ms)} avg`"
      />
    </div>

    <div class="detail-grid mt-16">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Message activity</h3>
            <div class="sub">Last 14 days for this bot</div>
          </div>
          <div class="chart-legend">
            <span class="key"><span class="swatch" style="background: #6366f1"></span>In</span>
            <span class="key"><span class="swatch" style="background: #10b981"></span>Out</span>
          </div>
        </div>
        <div class="card-body">
          <ActivityChart :series="series" :height="210" />
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>Connection</h3>
            <div class="sub">Runtime and delivery details</div>
          </div>
          <button class="btn btn-ghost btn-icon btn-sm" type="button" title="Refresh" @click="emit('refresh')">
            <Icon name="refresh" :size="14" />
          </button>
        </div>
        <div class="card-body">
          <div class="kv-list">
            <div class="kv">
              <span class="k">Status</span>
              <span class="v">{{ bot.status_message || '—' }}</span>
            </div>
            <div class="kv">
              <span class="k">Mode</span>
              <span class="v">{{ bot.launch_mode === 'webhook' ? 'Webhook' : 'Long polling' }}</span>
            </div>
            <div class="kv">
              <span class="k">Token</span>
              <span class="v mono">{{ bot.token_hint || '—' }}</span>
            </div>
            <div class="kv">
              <span class="k">AI provider</span>
              <span class="v">
                {{ providerLabel(bot.ai_provider) }}
                <span class="muted">· {{ bot.ai_model || 'not set' }}</span>
              </span>
            </div>
            <div class="kv">
              <span class="k">Last update</span>
              <span class="v">{{ runtime.last_update_at ? relativeTime(runtime.last_update_at) : '—' }}</span>
            </div>
            <div class="kv">
              <span class="k">Last poll</span>
              <span class="v">{{ runtime.last_poll_at ? relativeTime(runtime.last_poll_at) : '—' }}</span>
            </div>
            <div class="kv">
              <span class="k">Worker</span>
              <span class="v">{{ bot.worker_online ? 'Connected' : 'Offline' }}</span>
            </div>
          </div>

          <div v-if="bot.launch_mode === 'webhook'" class="mt-12">
            <label class="label mb-8">Webhook URL</label>
            <CopyField :value="webhookUrl || 'Set a public base URL in Settings'" />
            <button
              class="btn btn-secondary btn-sm mt-8"
              type="button"
              :disabled="webhookLoading || !webhookUrl"
              @click="syncWebhook"
            >
              <span v-if="webhookLoading" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="refresh" :size="13" />
              Re-register webhook
            </button>
          </div>

          <div v-if="runtime.last_error" class="banner banner--red mt-12" style="margin-bottom: 0">
            <Icon name="alert-triangle" :size="15" />
            <div class="grow tiny">{{ runtime.last_error }}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="split-2 mt-16">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Diagnostics</h3>
            <div class="sub">Verify Telegram and the AI provider independently</div>
          </div>
        </div>
        <div class="card-body">
          <div class="flex between gap-12 wrap">
            <div>
              <div class="strong">Telegram connection</div>
              <div class="tiny muted">Calls getMe with the stored token.</div>
            </div>
            <button class="btn btn-secondary btn-sm" type="button" :disabled="telegramLoading" @click="testTelegram">
              <span v-if="telegramLoading" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="wifi" :size="14" />
              Test Telegram
            </button>
          </div>
          <div v-if="telegramResult" class="test-reply">
            <template v-if="telegramResult.error">
              <span style="color: var(--red)">{{ telegramResult.error }}</span>
            </template>
            <template v-else>
              Connected as <strong>@{{ telegramResult.username }}</strong>
              <span class="muted"> · {{ telegramResult.first_name }}</span>
            </template>
          </div>

          <div class="divider"></div>

          <div class="flex between gap-12 wrap">
            <div>
              <div class="strong">AI provider</div>
              <div class="tiny muted">Sends a small test prompt with your context.</div>
            </div>
            <button
              class="btn btn-secondary btn-sm"
              type="button"
              :disabled="aiLoading || !bot.ai_configured"
              @click="testAi"
            >
              <span v-if="aiLoading" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="sparkles" :size="14" />
              Test AI
            </button>
          </div>
          <input v-model="aiPrompt" class="input mt-8" placeholder="Test prompt" />
          <div v-if="!bot.ai_configured" class="hint mt-4">
            Configure the provider in Settings → AI provider first.
          </div>
          <div v-if="aiError" class="test-reply" style="color: var(--red)">{{ aiError }}</div>
          <div v-else-if="aiResult" class="test-reply">
            {{ aiResult.reply }}
            <div class="tiny muted mt-8">
              {{ aiResult.model }} · {{ aiResult.latency_ms }} ms · {{ aiResult.context_files }} context files
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>Knowledge & queue</h3>
            <div class="sub">What the bot knows and what is pending</div>
          </div>
        </div>
        <div class="card-body">
          <div class="ai-panel-row">
            <span class="k">Context files</span>
            <span class="v">{{ stats?.context_files ?? 0 }}</span>
          </div>
          <div class="ai-panel-row">
            <span class="k">History window</span>
            <span class="v">{{ bot.history_limit }} messages</span>
          </div>
          <div class="ai-panel-row">
            <span class="k">Context limit</span>
            <span class="v">{{ formatNumber(bot.context_max_chars) }} chars</span>
          </div>
          <div class="ai-panel-row">
            <span class="k">Outbox waiting</span>
            <span class="v">{{ outbox.queued || 0 }}</span>
          </div>
          <div class="ai-panel-row">
            <span class="k">Outbox failed</span>
            <span class="v" :style="outbox.failed ? 'color: var(--red)' : ''">{{ outbox.failed || 0 }}</span>
          </div>
          <div class="ai-panel-row">
            <span class="k">AI queued</span>
            <span class="v">{{ aiStats.queued || 0 }}</span>
          </div>
          <div class="flex gap-8 mt-16">
            <button class="btn btn-secondary btn-sm" type="button" @click="emit('open-tab', 'context')">
              <Icon name="book" :size="14" />
              Manage context
            </button>
            <button class="btn btn-secondary btn-sm" type="button" @click="emit('open-tab', 'chats')">
              <Icon name="message" :size="14" />
              Open chats
            </button>
          </div>
        </div>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-header">
        <div>
          <h3>Recent events</h3>
          <div class="sub">Latest activity for this bot</div>
        </div>
        <button class="btn btn-ghost btn-sm" type="button" @click="emit('open-tab', 'logs')">
          View logs <Icon name="arrow-right" :size="13" />
        </button>
      </div>
      <div v-if="!stats?.recent_events?.length" class="empty" style="padding: 28px">
        <div class="empty-icon"><Icon name="activity" :size="22" /></div>
        <h4>No events yet</h4>
        <p>Start the bot and receive a message to see activity here.</p>
      </div>
      <LogFeed v-else :items="stats.recent_events" :show-bot="false" />
    </div>
  </div>
</template>
