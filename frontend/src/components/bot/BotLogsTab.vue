<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import LogFeed from '../LogFeed.vue'
import { api, buildQuery } from '../../lib/api'
import { formatNumber } from '../../lib/format'
import { useToastStore } from '../../stores/toast'

const props = defineProps({
  bot: { type: Object, required: true }
})

const toast = useToastStore()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pages = ref(1)
const pageSize = 30
const level = ref('')
const search = ref('')
const loading = ref(true)
const error = ref('')
const levelCounts = ref({})
let searchTimer = null

const levels = [
  { value: '', label: 'All levels' },
  { value: 'info', label: 'Info' },
  { value: 'warning', label: 'Warnings' },
  { value: 'error', label: 'Errors' }
]

const summary = computed(() => {
  const info = levelCounts.value.info || 0
  const warning = levelCounts.value.warning || 0
  const errors = levelCounts.value.error || 0
  return { info, warning, errors }
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const query = buildQuery({
      bot_id: props.bot.id,
      level: level.value,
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

function changeLevel(value) {
  level.value = value
  page.value = 1
  load()
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    page.value = 1
    load()
  }, 300)
}

function changePage(delta) {
  const next = page.value + delta
  if (next < 1 || next > pages.value) return
  page.value = next
  load()
}

onMounted(load)
watch(() => props.bot.id, () => {
  page.value = 1
  level.value = ''
  search.value = ''
  load()
})
onUnmounted(() => {
  if (searchTimer) window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="card">
    <div class="card-header">
      <div>
        <h3>Activity log</h3>
        <div class="sub">
          Every admin and bot action for {{ bot.name }} · {{ formatNumber(total) }} events
        </div>
      </div>
      <div class="flex gap-6">
        <button class="btn btn-ghost btn-sm" type="button" :disabled="loading" @click="load">
          <Icon name="refresh" :size="14" />
          Refresh
        </button>
      </div>
    </div>

    <div class="card-body" style="padding: 12px 18px; border-bottom: 1px solid var(--border)">
      <div class="filter-bar">
        <div class="search-box">
          <Icon name="search" :size="15" />
          <input
            v-model="search"
            class="input"
            placeholder="Search messages or actions"
            @input="onSearch"
          />
        </div>
        <div class="flex gap-6 wrap">
          <button
            v-for="item in levels"
            :key="item.value"
            type="button"
            class="chip"
            :class="{ active: level === item.value }"
            @click="changeLevel(item.value)"
          >
            {{ item.label }}
            <span v-if="item.value === 'error' && summary.errors" class="count">{{ summary.errors }}</span>
            <span v-else-if="item.value === 'warning' && summary.warning" class="count">{{ summary.warning }}</span>
            <span v-else-if="item.value === 'info' && summary.info" class="count">{{ summary.info }}</span>
          </button>
        </div>
      </div>
    </div>

    <div v-if="loading" class="loading-block"><span class="spinner"></span> Loading events…</div>
    <div v-else-if="error" class="empty">
      <div class="empty-icon"><Icon name="alert-circle" :size="22" /></div>
      <h4>Could not load the log</h4>
      <p>{{ error }}</p>
      <button class="btn btn-secondary btn-sm mt-8" type="button" @click="load">Try again</button>
    </div>
    <div v-else-if="!items.length" class="empty">
      <div class="empty-icon"><Icon name="activity" :size="22" /></div>
      <h4>No events found</h4>
      <p v-if="search || level">Try clearing the search or level filter.</p>
      <p v-else>Bot starts, messages, AI replies and admin actions will appear here.</p>
    </div>
    <LogFeed v-else :items="items" :show-bot="false" />

    <div v-if="pages > 1 && !loading" class="pagination">
      <span>Page {{ page }} of {{ pages }}</span>
      <div class="pages">
        <button class="btn btn-secondary btn-sm" type="button" :disabled="page <= 1" @click="changePage(-1)">
          <Icon name="chevron-left" :size="13" /> Previous
        </button>
        <button class="btn btn-secondary btn-sm" type="button" :disabled="page >= pages" @click="changePage(1)">
          Next <Icon name="chevron-right" :size="13" />
        </button>
      </div>
    </div>
  </div>
</template>
