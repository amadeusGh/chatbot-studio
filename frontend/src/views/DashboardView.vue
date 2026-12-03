<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Avatar from '../components/Avatar.vue'
import StatusBadge from '../components/StatusBadge.vue'
import StatCard from '../components/StatCard.vue'
import ActivityChart from '../components/ActivityChart.vue'
import EmptyState from '../components/EmptyState.vue'
import { api, buildQuery } from '../lib/api'
import {
  aiErrorLabel,
  formatDuration,
  formatMoney,
  formatNumber,
  formatTokens,
  messagePreview,
  providerLabel,
  relativeTime,
  truncate
} from '../lib/format'
import { useToastStore } from '../stores/toast'
import { useSystemStore } from '../stores/system'

const router = useRouter()
const toast = useToastStore()
const system = useSystemStore()

const data = ref(null)
const usage = ref(null)
const usageLoading = ref(true)
const usageDays = ref(7)
const loading = ref(true)
const error = ref('')
let timer = null

const series = computed(() => data.value?.series || [])
const unanswered = computed(() => data.value?.unanswered || [])
const bots = computed(() => data.value?.bots_list || [])
const worker = computed(() => data.value?.worker || system.worker)
const queue = computed(() => data.value?.queue || system.queue)
const seriesTotal = computed(() =>
  series.value.reduce((total, day) => total + (day.total || 0), 0)
)
const usageTotals = computed(() => usage.value?.totals || {})
const usageSeries = computed(() => usage.value?.series || [])
const usageHasData = computed(() => (usageTotals.value.requests || 0) > 0)
const exhaustedBots = computed(() =>
  (usage.value?.bots || []).filter((bot) => bot.exhausted)
)

async function loadUsage() {
  usageLoading.value = true
  try {
    usage.value = await api.get(
      `/api/stats/ai-usage${buildQuery({ days: usageDays.value })}`
    )
  } catch {
    usage.value = null
  } finally {
    usageLoading.value = false
  }
}

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    data.value = await api.get('/api/stats/overview')
    error.value = ''
  } catch (err) {
    error.value = err.message
    if (!silent) toast.error(err.message)
  } finally {
    loading.value = false
  }
  loadUsage()
}

function changeUsageDays(days) {
  if (usageDays.value === days) return
  usageDays.value = days
  loadUsage()
}

function budgetPercent(bot) {
  if (!bot.budget_usd) return 0
  return Math.min(100, Math.round((bot.spent_today_usd / bot.budget_usd) * 100))
}

function openChats(conversation) {
  router.push({
    name: 'bot-detail',
    params: { id: conversation.bot_id },
    query: { tab: 'chats', conversation: conversation.id, filter: 'needs_reply' }
  })
}

function eventIcon(level) {
  return level === 'error' ? 'alert-circle' : level === 'warning' ? 'alert-triangle' : 'info'
}

onMounted(() => {
  load()
  timer = window.setInterval(() => load(true), 15000)
  system.refresh()
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Overview</h1>
        <p class="page-subtitle">
          Live state of your bots, conversations and the reply queue.
        </p>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" type="button" :disabled="loading" @click="load()">
          <Icon name="refresh" :size="15" />
          Refresh
        </button>
        <RouterLink to="/bots?create=1" class="btn btn-primary">
          <Icon name="plus" :size="16" />
          New bot
        </RouterLink>
      </div>
    </div>

    <div v-if="!worker.online" class="banner banner--amber">
      <Icon name="alert-triangle" :size="17" />
      <div class="grow">
        <div class="banner-title">The worker is offline</div>
        <div class="banner-text">
          Bots cannot receive or send messages until the worker process is running.
        </div>
      </div>
      <div class="banner-actions">
        <RouterLink to="/settings" class="btn btn-sm btn-secondary">Open instructions</RouterLink>
      </div>
    </div>

    <div v-if="data && data.conversations.unanswered > 0" class="banner banner--blue">
      <Icon name="message" :size="17" />
      <div class="grow">
        <div class="banner-title">
          {{ formatNumber(data.conversations.unanswered) }} conversation{{
            data.conversations.unanswered === 1 ? '' : 's'
          }}
          {{ data.conversations.unanswered === 1 ? 'needs' : 'need' }} a reply
        </div>
        <div class="banner-text">
          AI replies may have failed, or a subscriber is waiting for a human. Open the chats below
          to respond manually.
        </div>
      </div>
      <div class="banner-actions">
        <button class="btn btn-sm btn-secondary" type="button" @click="unanswered[0] && openChats(unanswered[0])">
          Open first chat
        </button>
      </div>
    </div>

    <div v-if="error && !data" class="banner banner--red">
      <Icon name="alert-circle" :size="17" />
      <div class="grow">
        <div class="banner-title">Could not load dashboard</div>
        <div class="banner-text">{{ error }}</div>
      </div>
      <div class="banner-actions">
        <button class="btn btn-sm btn-secondary" type="button" @click="load()">Try again</button>
      </div>
    </div>

    <div class="stat-grid">
      <StatCard
        label="Active bots"
        :value="data ? `${data.bots.running}/${data.bots.total}` : '—'"
        icon="bot"
        tone="indigo"
      >
        <span v-if="data && data.bots.error" class="warn">
          {{ data.bots.error }} with errors
        </span>
        <span v-else-if="data && data.bots.starting" class="warn">
          {{ data.bots.starting }} starting
        </span>
        <span v-else>All systems normal</span>
      </StatCard>
      <StatCard
        label="Subscribers"
        :value="data ? formatNumber(data.subscribers.total) : '—'"
        icon="users"
        tone="blue"
      >
        <span class="up">+{{ formatNumber(data?.subscribers.today || 0) }}</span>
        <span>new today</span>
      </StatCard>
      <StatCard
        label="Messages today"
        :value="data ? formatNumber(data.messages.today) : '—'"
        icon="message"
        tone="green"
      >
        <span>{{ formatNumber(data?.messages.inbound_today || 0) }} in</span>
        <span class="muted">·</span>
        <span>{{ formatNumber(data?.messages.outbound_today || 0) }} out</span>
      </StatCard>
      <StatCard
        label="Needs reply"
        :value="data ? formatNumber(data.conversations.unanswered) : '—'"
        icon="inbox"
        tone="amber"
      >
        <span v-if="data && data.conversations.unanswered" class="warn">Waiting for a human</span>
        <span v-else>Everything answered</span>
      </StatCard>
    </div>

    <div class="dashboard-grid">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Message activity</h3>
            <div class="sub">Incoming and outgoing messages over the last 14 days</div>
          </div>
          <div class="chart-legend">
            <span class="key"><span class="swatch" style="background: #6366f1"></span>Incoming</span>
            <span class="key"><span class="swatch" style="background: #10b981"></span>Outgoing</span>
          </div>
        </div>
        <div class="card-body" style="padding-bottom: 10px">
          <div v-if="loading && !data" class="skeleton" style="height: 190px"></div>
          <ActivityChart v-else :series="series" :height="200" />
          <div class="flex between mt-8">
            <span class="tiny muted">{{ formatNumber(seriesTotal) }} messages in this period</span>
            <RouterLink to="/activity" class="link-arrow tiny">
              View activity <Icon name="arrow-right" :size="12" />
            </RouterLink>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>AI & queue health</h3>
            <div class="sub">Reply pipeline at a glance</div>
          </div>
          <span class="badge" :class="worker.online ? 'badge--green' : 'badge--red'">
            <span class="dot"></span>
            {{ worker.online ? 'Online' : 'Offline' }}
          </span>
        </div>
        <div class="card-body">
          <div class="flex gap-16" style="align-items: center">
            <div
              class="ring"
              :style="{ '--p': data?.ai.success_rate ?? 0 }"
              :title="`${data?.ai.success_rate ?? 0}% AI success rate`"
            >
              <div class="ring-inner">
                {{ data?.ai.success_rate !== null && data?.ai.success_rate !== undefined ? `${data.ai.success_rate}%` : '—' }}
              </div>
            </div>
            <div>
              <div class="strong">AI success rate</div>
              <div class="tiny muted mt-4">
                {{ formatNumber(data?.ai.done_7d || 0) }} replies · {{ formatNumber(data?.ai.failed_7d || 0) }} failed
              </div>
              <div class="tiny muted mt-4">
                Avg. generation {{ formatDuration(data?.ai.avg_latency_ms) }}
              </div>
            </div>
          </div>

          <div class="mt-16">
            <div class="ai-panel-row">
              <span class="k">AI queue</span>
              <span class="v">{{ queue.ai_queued || 0 }} queued · {{ queue.ai_processing || 0 }} working</span>
            </div>
            <div class="ai-panel-row">
              <span class="k">Outbox</span>
              <span class="v">{{ queue.outbox_queued || 0 }} waiting</span>
            </div>
            <div class="ai-panel-row">
              <span class="k">Failed in 24h</span>
              <span class="v" :class="{ 'text-2': !queue.ai_failed_24h }">
                {{ queue.ai_failed_24h || 0 }}
              </span>
            </div>
            <div class="ai-panel-row">
              <span class="k">Worker</span>
              <span class="worker-state" :class="{ online: worker.online }">
                <span class="dot"></span>
                {{ worker.online ? 'Heartbeat healthy' : 'No heartbeat' }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-header">
        <div>
          <h3>AI usage &amp; cost</h3>
          <div class="sub">
            Tokens, estimated spend and provider reliability across your bots
          </div>
        </div>
        <div class="flex gap-8 items-center wrap">
          <div class="segmented">
            <button
              v-for="option in [7, 14, 30]"
              :key="option"
              type="button"
              :class="{ active: usageDays === option }"
              @click="changeUsageDays(option)"
            >
              {{ option }}d
            </button>
          </div>
          <RouterLink to="/settings" class="link-arrow tiny">
            Model pricing <Icon name="arrow-right" :size="12" />
          </RouterLink>
        </div>
      </div>
      <div class="card-body">
        <div v-if="exhaustedBots.length" class="banner banner--amber" style="margin-bottom: 14px">
          <Icon name="alert-triangle" :size="17" />
          <div class="grow">
            <div class="banner-title">
              {{ exhaustedBots.length }} bot{{ exhaustedBots.length === 1 ? '' : 's' }}
              reached the daily AI budget
            </div>
            <div class="banner-text">
              New messages are kept for manual replies until the budget resets at midnight.
              Raise the limit in bot settings or reply from the Chats tab.
            </div>
          </div>
        </div>

        <div class="usage-metrics">
          <div class="usage-metric">
            <span class="usage-k">Estimated spend</span>
            <span class="usage-v">{{ formatMoney(usageTotals.cost_usd) }}</span>
            <span class="usage-foot">last {{ usageDays }} days</span>
          </div>
          <div class="usage-metric">
            <span class="usage-k">Tokens processed</span>
            <span class="usage-v">{{ formatTokens(usageTotals.tokens) }}</span>
            <span class="usage-foot">
              {{ formatTokens(usageTotals.prompt_tokens || 0) }} in ·
              {{ formatTokens(usageTotals.completion_tokens || 0) }} out
            </span>
          </div>
          <div class="usage-metric">
            <span class="usage-k">Average latency</span>
            <span class="usage-v">{{ formatDuration(usageTotals.avg_latency_ms) }}</span>
            <span class="usage-foot">
              {{ formatNumber(usageTotals.done || 0) }} successful replies
            </span>
          </div>
          <div class="usage-metric">
            <span class="usage-k">AI vs manual</span>
            <span class="usage-v">
              {{ usageTotals.ai_share === null || usageTotals.ai_share === undefined ? '—' : `${usageTotals.ai_share}%` }}
            </span>
            <span class="usage-foot">
              {{ formatNumber(usageTotals.ai_replies || 0) }} AI ·
              {{ formatNumber(usageTotals.manual_replies || 0) }} manual
            </span>
          </div>
        </div>

        <div class="usage-chart mt-16">
          <div class="flex between gap-12 wrap mb-8">
            <span class="hint">Estimated cost per day</span>
            <span class="chart-legend">
              <span class="key"><span class="swatch" style="background: #f59e0b"></span>Estimated spend</span>
            </span>
          </div>
          <div v-if="usageLoading && !usage" class="skeleton" style="height: 170px"></div>
          <div v-else-if="!usageHasData" class="empty" style="padding: 26px 16px">
            <div class="empty-icon" style="background: var(--accent-soft); color: var(--accent)">
              <Icon name="cpu" :size="20" />
            </div>
            <h4>No AI usage in this period</h4>
            <p>Usage, tokens and estimated spend appear after the worker generates a reply.</p>
          </div>
          <ActivityChart
            v-else
            :series="usageSeries"
            :height="175"
            primary-key="cost_usd"
            primary-label="estimated cost"
            primary-color="#f59e0b"
            :format-value="formatMoney"
            aria-label="Daily estimated AI spend"
          />
        </div>

        <div v-if="usageHasData" class="usage-breakdown mt-16">
          <div class="usage-block">
            <div class="usage-block-title">By provider</div>
            <div
              v-for="provider in (usage?.providers || []).slice(0, 6)"
              :key="provider.provider"
              class="usage-row"
            >
              <div class="usage-row-main">
                <span class="usage-name">{{ providerLabel(provider.provider) }}</span>
                <span class="hint">
                  {{ formatNumber(provider.requests) }} calls ·
                  {{ formatTokens(provider.tokens) }} tokens
                </span>
              </div>
              <span class="usage-amount">{{ formatMoney(provider.cost_usd) }}</span>
            </div>
            <div v-if="!usage?.providers?.length" class="hint">No provider data yet.</div>
          </div>

          <div class="usage-block">
            <div class="usage-block-title">By model</div>
            <div
              v-for="model in (usage?.models || []).slice(0, 6)"
              :key="`${model.provider}:${model.model}`"
              class="usage-row"
            >
              <div class="usage-row-main">
                <span class="usage-name mono">{{ model.model }}</span>
                <span class="hint">
                  {{ providerLabel(model.provider) }} · {{ formatNumber(model.requests) }} calls ·
                  {{ formatTokens(model.tokens) }} tokens
                </span>
              </div>
              <span class="usage-amount">{{ formatMoney(model.cost_usd) }}</span>
            </div>
            <div v-if="!usage?.models?.length" class="hint">No model data yet.</div>
          </div>

          <div class="usage-block">
            <div class="usage-block-title">Bots &amp; budgets</div>
            <div
              v-for="bot in (usage?.bots || []).slice(0, 6)"
              :key="bot.id"
              class="usage-row"
            >
              <div class="usage-row-main">
                <span class="usage-name truncate">{{ bot.name }}</span>
                <span v-if="bot.budget_usd" class="hint">
                  {{ formatMoney(bot.spent_today_usd) }} today of
                  {{ formatMoney(bot.budget_usd) }} · {{ formatMoney(bot.cost_usd) }} in period
                </span>
                <span v-else class="hint">
                  {{ formatMoney(bot.cost_usd) }} · {{ formatTokens(bot.tokens) }} tokens
                </span>
                <div v-if="bot.budget_usd" class="progress mt-8" style="height: 4px">
                  <div
                    class="progress-bar"
                    :class="{ 'progress-bar--red': bot.exhausted }"
                    :style="{ width: `${budgetPercent(bot)}%` }"
                  ></div>
                </div>
              </div>
              <span v-if="bot.exhausted" class="badge badge--red">Exhausted</span>
              <span v-else class="usage-amount">{{ formatMoney(bot.cost_usd) }}</span>
            </div>
            <div v-if="!usage?.bots?.length" class="hint">No bot usage yet.</div>
          </div>

          <div class="usage-block">
            <div class="usage-block-title">Provider errors</div>
            <div
              v-for="error in usage?.errors || []"
              :key="error.type"
              class="usage-row"
            >
              <div class="usage-row-main">
                <span class="usage-name">{{ aiErrorLabel(error.type) }}</span>
                <span class="hint">failed AI requests</span>
              </div>
              <span class="usage-amount danger-text">{{ formatNumber(error.count) }}</span>
            </div>
            <div v-if="!usage?.errors?.length" class="hint">
              No provider errors in this period.
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="dashboard-grid">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Your bots</h3>
            <div class="sub">Status and activity per bot</div>
          </div>
          <RouterLink to="/bots" class="link-arrow tiny">
            All bots <Icon name="arrow-right" :size="12" />
          </RouterLink>
        </div>
        <div v-if="loading && !data" class="card-body">
          <div class="skeleton" style="height: 120px"></div>
        </div>
        <div v-else-if="!bots.length" class="empty" style="padding: 30px">
          <div class="empty-icon"><Icon name="bot" :size="22" /></div>
          <h4>No bots yet</h4>
          <p>Create your first Telegram bot, connect an AI provider and launch it.</p>
          <RouterLink to="/bots?create=1" class="btn btn-primary btn-sm mt-8">
            <Icon name="plus" :size="14" /> Create a bot
          </RouterLink>
        </div>
        <div v-else class="list">
          <RouterLink
            v-for="bot in bots"
            :key="bot.id"
            :to="`/bots/${bot.id}`"
            class="list-item bot-row"
            style="color: inherit"
          >
            <Avatar :name="bot.name" />
            <div class="grow">
              <div class="flex gap-6">
                <span class="title truncate">{{ bot.name }}</span>
                <StatusBadge :status="bot.status" />
              </div>
              <div class="sub">
                {{ bot.telegram_username ? `@${bot.telegram_username}` : 'Token not verified' }}
                · {{ bot.launch_mode === 'webhook' ? 'Webhook' : 'Long polling' }}
                · {{ bot.ai_model || 'AI not configured' }}
              </div>
            </div>
            <div class="meta">
              <div class="value">{{ formatNumber(bot.subscribers || 0) }}</div>
              <div>subscribers</div>
            </div>
            <div v-if="bot.unanswered" class="badge badge--amber">
              {{ bot.unanswered }} waiting
            </div>
            <Icon name="chevron-right" :size="15" class="muted" />
          </RouterLink>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>Needs attention</h3>
            <div class="sub">Conversations waiting for a reply</div>
          </div>
          <RouterLink to="/bots" class="link-arrow tiny">
            Bots <Icon name="arrow-right" :size="12" />
          </RouterLink>
        </div>
        <div v-if="!unanswered.length" class="empty" style="padding: 32px 20px">
          <div class="empty-icon" style="background: var(--green-soft); color: var(--green)">
            <Icon name="check" :size="22" />
          </div>
          <h4>All caught up</h4>
          <p>No unanswered conversations right now.</p>
        </div>
        <div v-else class="list">
          <button
            v-for="conversation in unanswered"
            :key="conversation.id"
            type="button"
            class="list-item"
            style="width: 100%; background: transparent; border-left: 0; border-right: 0; border-top: 0; text-align: left"
            @click="openChats(conversation)"
          >
            <Avatar :name="conversation.subscriber.name" size="sm" />
            <div class="grow">
              <div class="title truncate">{{ conversation.subscriber.name }}</div>
              <div class="sub truncate">
                {{ conversation.bot.name }} ·
                {{ messagePreview(conversation.last_message?.text, 48) }}
              </div>
            </div>
            <div class="meta">
              {{ relativeTime(conversation.last_inbound_at) }}
            </div>
            <span class="dot-unread"></span>
          </button>
        </div>
      </div>
    </div>

    <div class="card mt-16">
      <div class="card-header">
        <div>
          <h3>Recent activity</h3>
          <div class="sub">Latest events across the platform</div>
        </div>
        <RouterLink to="/activity" class="link-arrow tiny">
          Full audit log <Icon name="arrow-right" :size="12" />
        </RouterLink>
      </div>
      <div v-if="!data?.recent_events?.length" class="empty" style="padding: 28px">
        <div class="empty-icon"><Icon name="activity" :size="22" /></div>
        <h4>No events yet</h4>
        <p>Bot activity, AI replies and admin actions will appear here.</p>
      </div>
      <div v-else class="log-list">
        <div v-for="event in data.recent_events" :key="event.id" class="log-row">
          <span class="log-level" :class="event.level">
            <Icon :name="eventIcon(event.level)" :size="13" />
          </span>
          <div class="log-main">
            <div class="flex gap-6 wrap">
              <span class="log-action">{{ event.action }}</span>
              <span v-if="event.bot_name" class="tiny muted">{{ event.bot_name }}</span>
            </div>
            <div class="log-msg">{{ truncate(event.message, 160) }}</div>
          </div>
          <div class="log-meta">{{ relativeTime(event.created_at) }}</div>
        </div>
      </div>
    </div>
  </div>
</template>
