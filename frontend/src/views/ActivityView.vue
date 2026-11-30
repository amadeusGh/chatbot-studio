<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import Icon from '../components/Icon.vue'
import ActivityChart from '../components/ActivityChart.vue'
import LogFeed from '../components/LogFeed.vue'
import { api, buildQuery } from '../lib/api'
import { formatNumber } from '../lib/format'
import { useToastStore } from '../stores/toast'

const toast = useToastStore()

const items = ref([])
const total = ref(0)
const page = ref(1)
const pages = ref(1)
const pageSize = 40
const level = ref('')
const actor = ref('')
const botId = ref('')
const search = ref('')
const loading = ref(true)
const error = ref('')
const levelCounts = ref({})
const bots = ref([])
const series = ref([])
const chartLoading = ref(true)
let searchTimer = null

const levels = [
  { value: '', label: 'All' },
  { value: 'info', label: 'Info' },
  { value: 'warning', label: 'Warnings' },
  { value: 'error', label: 'Errors' }
]

const actors = [
  { value: '', label: 'All actors' },
  { value: 'admin', label: 'Administrators' },
  { value: 'bot', label: 'Bots' },
  { value: 'worker', label: 'Worker' },
  { value: 'system', label: 'System' },
  { value: 'anonymous', label: 'Anonymous' }
]

const seriesTotal = computed(() =>
  series.value.reduce((sum, day) => sum + (day.total || 0), 0)
)

const hasFilters = computed(() => Boolean(level.value || actor.value || botId.value || search.value.trim()))

async function loadBots() {
  try {
    const data = await api.get('/api/bots')
    bots.value = data.items
  } catch {
    /* the filter is optional */
  }
}

async function loadChart() {
  chartLoading.value = true
  try {
    const data = await api.get('/api/stats/activity?days=30')
    series.value = data.items
  } catch {
    series.value = []
  } finally {
    chartLoading.value = false
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const query = buildQuery({
      bot_id: botId.value,
      level: level.value,
      actor_type: actor.value,
      search: search.value.trim(),
      page: page.value,
      page_size: pageSize
    })
    const data = await api.get(`/api/logs${query}`)
    items.value = data.items
    total.value = data.total
    pages.value = data.pages
    levelCounts.value = data.level_counts || {}
  } catch (err) {
    error.value = err.message
    toast.error(err.message)
  } finally {
    loading.value = false
  }
}

function refresh() {
  load()
  loadChart()
}

function changeLevel(value) {
  level.value = value
  page.value = 1
  load()
}

function onFilterChange() {
  page.value = 1
  load()
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(onFilterChange, 300)
}

function clearFilters() {
  level.value = ''
  actor.value = ''
  botId.value = ''
  search.value = ''
  page.value = 1
  load()
}

function changePage(delta) {
  const next = page.value + delta
  if (next < 1 || next > pages.value) return
  page.value = next
  load()
}

onMounted(() => {
  load()
  loadBots()
  loadChart()
})

onUnmounted(() => {
  if (searchTimer) window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Activity</h1>
        <p class="page-subtitle">
          A complete audit trail of administrator, bot and worker actions.
        </p>
      </div>
      <div class="page-actions">
        <button class="btn btn-secondary" type="button" :disabled="loading" @click="refresh">
          <Icon name="refresh" :size="15" />
          Refresh
        </button>
      </div>
    </div>

    <div class="card mb-16">
      <div class="card-header">
        <div>
          <h3>Messages over the last 30 days</h3>
          <div class="sub">{{ formatNumber(seriesTotal) }} messages across all bots</div>
        </div>
        <div class="chart-legend">
          <span class="key"><span class="swatch" style="background: #6366f1"></span>Incoming</span>
          <span class="key"><span class="swatch" style="background: #10b981"></span>Outgoing</span>
        </div>
      </div>
      <div class="card-body">
        <div v-if="chartLoading" class="skeleton" style="height: 180px"></div>
        <ActivityChart v-else :series="series" :height="190" />
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h3>Audit log</h3>
          <div class="sub">
            {{ formatNumber(total) }} event{{ total === 1 ? '' : 's' }}
            <template v-if="hasFilters"> matching your filters</template>
          </div>
        </div>
        <button
          v-if="hasFilters"
          class="btn btn-ghost btn-sm"
          type="button"
          @click="clearFilters"
        >
          <Icon name="x" :size="13" />
          Clear filters
        </button>
      </div>

      <div class="card-body" style="padding: 12px 18px; border-bottom: 1px solid var(--border)">
        <div class="filter-bar">
          <div class="search-box">
            <Icon name="search" :size="15" />
            <input
              v-model="search"
              class="input"
              placeholder="Search actions, messages or actor IDs"
              @input="onSearch"
            />
          </div>
          <select v-model="actor" class="select" @change="onFilterChange">
            <option v-for="item in actors" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
          <select v-model="botId" class="select" @change="onFilterChange">
            <option value="">All bots</option>
            <option v-for="bot in bots" :key="bot.id" :value="String(bot.id)">
              {{ bot.name }}
            </option>
          </select>
          <div class="flex gap-4 wrap">
            <button
              v-for="item in levels"
              :key="item.value"
              type="button"
              class="chip"
              :class="{ active: level === item.value }"
              @click="changeLevel(item.value)"
            >
              {{ item.label }}
              <span v-if="item.value === 'error' && levelCounts.error" class="count">
                {{ levelCounts.error }}
              </span>
              <span v-else-if="item.value === 'warning' && levelCounts.warning" class="count">
                {{ levelCounts.warning }}
              </span>
            </button>
          </div>
        </div>
      </div>

      <div v-if="loading" class="loading-block"><span class="spinner"></span> Loading events…</div>
      <div v-else-if="error" class="empty">
        <div class="empty-icon"><Icon name="alert-circle" :size="22" /></div>
        <h4>Could not load the audit log</h4>
        <p>{{ error }}</p>
        <button class="btn btn-secondary btn-sm mt-8" type="button" @click="load">Try again</button>
      </div>
      <div v-else-if="!items.length" class="empty">
        <div class="empty-icon"><Icon name="activity" :size="22" /></div>
        <h4>No events found</h4>
        <p v-if="hasFilters">Try clearing or changing the filters above.</p>
        <p v-else>Platform activity will be recorded here.</p>
      </div>
      <LogFeed v-else :items="items" />

      <div v-if="pages > 1 && !loading" class="pagination">
        <span>Page {{ page }} of {{ pages }}</span>
        <div class="pages">
          <button
            class="btn btn-secondary btn-sm"
            type="button"
            :disabled="page <= 1"
            @click="changePage(-1)"
          >
            <Icon name="chevron-left" :size="13" /> Previous
          </button>
          <button
            class="btn btn-secondary btn-sm"
            type="button"
            :disabled="page >= pages"
            @click="changePage(1)"
          >
            Next <Icon name="chevron-right" :size="13" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
