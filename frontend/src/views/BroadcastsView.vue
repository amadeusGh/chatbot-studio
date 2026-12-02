<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'
import Avatar from '../components/Avatar.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Modal from '../components/Modal.vue'
import EmptyState from '../components/EmptyState.vue'
import { api, buildQuery } from '../lib/api'
import {
  formatDate,
  formatNumber,
  platformName,
  relativeTime,
  truncate
} from '../lib/format'
import { useToastStore } from '../stores/toast'
import { useConfirmStore } from '../stores/confirm'

const toast = useToastStore()
const confirm = useConfirmStore()
const route = useRoute()

const campaigns = ref([])
const bots = ref([])
const tags = ref([])
const loading = ref(true)
const creating = ref(false)
const createOpen = ref(false)
const createError = ref('')
const preview = ref(null)
const previewing = ref(false)

const search = ref('')
const filter = ref('')
const botFilter = ref('')
let searchTimer = null
let listTimer = null

const form = reactive({
  bot_id: null,
  name: '',
  message_text: '',
  segment_type: 'all',
  segment_days: 30,
  segment_tag_id: null,
  schedule: false,
  scheduled_at: ''
})

const detailOpen = ref(false)
const detail = ref(null)
const detailLoading = ref(false)
const recipients = ref([])
const recipientsTotal = ref(0)
const recipientFilter = ref('')
const recipientSearch = ref('')
const detailBusy = ref(false)
let detailTimer = null
let recipientTimer = null
let recipientSearchTimer = null

const statusFilters = [
  { value: '', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'scheduled', label: 'Scheduled' },
  { value: 'finished', label: 'Finished' }
]

const canCreate = computed(
  () =>
    Boolean(form.bot_id) &&
    Boolean(form.name.trim()) &&
    Boolean(form.message_text.trim()) &&
    (form.segment_type !== 'tag' || Boolean(form.segment_tag_id)) &&
    (!form.schedule || Boolean(form.scheduled_at))
)

const detailActive = computed(
  () => detail.value && ['running', 'scheduled'].includes(detail.value.status)
)

function segmentLabel(campaign) {
  if (campaign.segment_type === 'active') {
    return `Active in the last ${campaign.segment_days} days`
  }
  if (campaign.segment_type === 'tag') {
    return campaign.segment_tag_name ? `Tag: ${campaign.segment_tag_name}` : 'Tagged segment'
  }
  return 'All subscribers'
}

async function load() {
  loading.value = true
  try {
    const query = buildQuery({
      status: filter.value,
      bot_id: botFilter.value,
      search: search.value.trim(),
      limit: 50
    })
    const data = await api.get(`/api/campaigns${query}`)
    campaigns.value = data.items
  } catch (err) {
    toast.error(err.message)
  } finally {
    loading.value = false
  }
}

async function loadSilently() {
  try {
    const query = buildQuery({
      status: filter.value,
      bot_id: botFilter.value,
      search: search.value.trim(),
      limit: 50
    })
    const data = await api.get(`/api/campaigns${query}`)
    campaigns.value = data.items
  } catch {
    /* transient polling errors should stay quiet */
  }
}

async function loadBots() {
  try {
    const data = await api.get('/api/bots')
    bots.value = data.items
  } catch (err) {
    toast.error(err.message)
  }
}

async function loadTags() {
  tags.value = []
  if (!form.bot_id) return
  try {
    const data = await api.get(`/api/bots/${form.bot_id}/tags`)
    tags.value = data.items
  } catch (err) {
    toast.error(err.message)
  }
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(load, 300)
}

function openCreate() {
  if (!bots.value.length) {
    toast.info('Create a bot first, then you can broadcast to its subscribers.')
    return
  }
  createError.value = ''
  preview.value = null
  Object.assign(form, {
    bot_id: bots.value[0].id,
    name: '',
    message_text: '',
    segment_type: 'all',
    segment_days: 30,
    segment_tag_id: null,
    schedule: false,
    scheduled_at: ''
  })
  loadTags()
  createOpen.value = true
}

async function runPreview() {
  if (!form.bot_id) return
  previewing.value = true
  preview.value = null
  try {
    preview.value = await api.post(`/api/bots/${form.bot_id}/campaigns/preview`, {
      segment_type: form.segment_type,
      segment_days: Number(form.segment_days) || 30,
      segment_tag_id: form.segment_type === 'tag' ? form.segment_tag_id : null
    })
  } catch (err) {
    createError.value = err.message
  } finally {
    previewing.value = false
  }
}

async function createCampaign() {
  if (!canCreate.value || creating.value) return
  creating.value = true
  createError.value = ''
  try {
    const payload = {
      name: form.name.trim(),
      message_text: form.message_text.trim(),
      segment_type: form.segment_type,
      segment_days: Number(form.segment_days) || 30,
      segment_tag_id: form.segment_type === 'tag' ? form.segment_tag_id : null
    }
    if (form.schedule && form.scheduled_at) {
      payload.scheduled_at = new Date(form.scheduled_at).toISOString()
    }
    const campaign = await api.post(`/api/bots/${form.bot_id}/campaigns`, payload)
    toast.success(
      campaign.status === 'scheduled'
        ? `Broadcast scheduled for ${formatDate(campaign.scheduled_at)}`
        : `Broadcast started for ${campaign.total_recipients} subscribers`
    )
    createOpen.value = false
    await load()
    openDetail(campaign)
  } catch (err) {
    createError.value = err.message
  } finally {
    creating.value = false
  }
}

async function openDetail(campaign) {
  detail.value = campaign
  detailOpen.value = true
  recipientFilter.value = ''
  recipientSearch.value = ''
  recipients.value = []
  await loadDetail()
  startDetailPolling()
}

async function loadDetail() {
  if (!detail.value) return
  detailLoading.value = true
  try {
    const id = detail.value.id
    const [campaign, people] = await Promise.all([
      api.get(`/api/campaigns/${id}`),
      api.get(
        `/api/campaigns/${id}/recipients${buildQuery({
          status: recipientFilter.value,
          search: recipientSearch.value.trim(),
          limit: 100
        })}`
      )
    ])
    detail.value = campaign
    recipients.value = people.items
    recipientsTotal.value = people.total
  } catch (err) {
    toast.error(err.message)
  } finally {
    detailLoading.value = false
  }
}

function startDetailPolling() {
  stopDetailPolling()
  detailTimer = window.setInterval(() => {
    if (detailOpen.value && detailActive.value) loadDetail()
  }, 2500)
  recipientTimer = window.setInterval(() => {
    if (detailOpen.value) loadSilently()
  }, 5000)
}

function onRecipientSearch() {
  if (recipientSearchTimer) window.clearTimeout(recipientSearchTimer)
  recipientSearchTimer = window.setTimeout(loadDetail, 300)
}

function stopDetailPolling() {
  if (detailTimer) window.clearInterval(detailTimer)
  if (recipientTimer) window.clearInterval(recipientTimer)
  detailTimer = null
  recipientTimer = null
}

function closeDetail() {
  detailOpen.value = false
  stopDetailPolling()
}

async function sendNow() {
  if (!detail.value) return
  detailBusy.value = true
  try {
    detail.value = await api.post(`/api/campaigns/${detail.value.id}/send-now`)
    toast.success('Broadcast started')
    loadSilently()
  } catch (err) {
    toast.error(err.message)
  } finally {
    detailBusy.value = false
  }
}

async function cancelCampaign() {
  if (!detail.value) return
  const ok = await confirm.ask({
    title: 'Cancel this broadcast?',
    message: 'Messages that have not been sent yet will be cancelled. This cannot be undone.',
    confirmLabel: 'Cancel broadcast',
    tone: 'danger'
  })
  if (!ok) return
  detailBusy.value = true
  try {
    detail.value = await api.post(`/api/campaigns/${detail.value.id}/cancel`)
    toast.info('Broadcast cancelled')
    await loadDetail()
    loadSilently()
  } catch (err) {
    toast.error(err.message)
  } finally {
    detailBusy.value = false
  }
}

async function deleteCampaign() {
  if (!detail.value) return
  const ok = await confirm.ask({
    title: 'Delete this broadcast?',
    message: 'The campaign and its delivery records will be removed. Sent messages stay in chats.',
    confirmLabel: 'Delete',
    tone: 'danger'
  })
  if (!ok) return
  detailBusy.value = true
  try {
    await api.delete(`/api/campaigns/${detail.value.id}`)
    toast.success('Broadcast deleted')
    closeDetail()
    await load()
  } catch (err) {
    toast.error(err.message)
  } finally {
    detailBusy.value = false
  }
}

watch(
  () => form.bot_id,
  () => {
    form.segment_tag_id = null
    preview.value = null
    loadTags()
  }
)

watch(
  () => [form.segment_type, form.segment_days, form.segment_tag_id, form.bot_id],
  () => {
    preview.value = null
  }
)

watch(
  () => form.schedule,
  (enabled) => {
    if (!enabled) form.scheduled_at = ''
  }
)

onMounted(async () => {
  if (route.query.bot) botFilter.value = Number(route.query.bot) || ''
  await Promise.all([load(), loadBots()])
  listTimer = window.setInterval(loadSilently, 6000)
})

onUnmounted(() => {
  if (searchTimer) window.clearTimeout(searchTimer)
  if (recipientSearchTimer) window.clearTimeout(recipientSearchTimer)
  if (listTimer) window.clearInterval(listTimer)
  stopDetailPolling()
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Broadcasts</h1>
        <p class="page-subtitle">
          Send one message to a whole audience. Pick a bot and a segment, review the reach,
          then send now or schedule it.
        </p>
      </div>
      <div class="page-actions">
        <button class="btn btn-primary" type="button" @click="openCreate">
          <Icon name="megaphone" :size="16" />
          New broadcast
        </button>
      </div>
    </div>

    <div class="filter-bar mb-16">
      <div class="search-box">
        <Icon name="search" :size="15" />
        <input
          v-model="search"
          class="input"
          placeholder="Search broadcasts"
          @input="onSearch"
        />
      </div>
      <select v-model="botFilter" class="select" style="max-width: 190px" @change="load">
        <option value="">All bots</option>
        <option v-for="bot in bots" :key="bot.id" :value="bot.id">{{ bot.name }}</option>
      </select>
      <div class="segmented">
        <button
          v-for="item in statusFilters"
          :key="item.value"
          type="button"
          :class="{ active: filter === item.value }"
          @click="filter = item.value; load()"
        >
          {{ item.label }}
        </button>
      </div>
      <button class="btn btn-ghost btn-sm" type="button" :disabled="loading" @click="load">
        <Icon name="refresh" :size="14" />
        Refresh
      </button>
    </div>

    <div v-if="loading" class="campaign-list">
      <div v-for="i in 3" :key="i" class="card card-body">
        <div class="skeleton" style="height: 96px"></div>
      </div>
    </div>

    <EmptyState
      v-else-if="!campaigns.length"
      icon="megaphone"
      title="No broadcasts yet"
      text="Send a launch announcement, a re-engagement nudge or an offer to a segment of your subscribers."
    >
      <button class="btn btn-primary" type="button" @click="openCreate">
        <Icon name="megaphone" :size="16" />
        New broadcast
      </button>
    </EmptyState>

    <div v-else class="campaign-list">
      <article
        v-for="campaign in campaigns"
        :key="campaign.id"
        class="campaign-card"
        @click="openDetail(campaign)"
      >
        <div class="campaign-top">
          <div class="campaign-icon">
            <Icon name="megaphone" :size="18" />
          </div>
          <div class="grow">
            <div class="flex gap-8 wrap">
              <strong class="campaign-name">{{ campaign.name }}</strong>
              <StatusBadge :status="campaign.status" />
            </div>
            <div class="hint">
              {{ campaign.bot_name }} · {{ segmentLabel(campaign) }}
            </div>
          </div>
          <div class="campaign-pct">{{ campaign.progress }}%</div>
        </div>

        <p class="campaign-preview">{{ truncate(campaign.message_text, 150) }}</p>

        <div class="progress">
          <div
            class="progress-bar"
            :class="{
              'progress-bar--red': campaign.status === 'cancelled',
              'progress-bar--green': campaign.status === 'completed'
            }"
            :style="{ width: `${campaign.progress}%` }"
          ></div>
        </div>

        <div class="campaign-stats">
          <span><b>{{ formatNumber(campaign.sent_count) }}</b> sent</span>
          <span v-if="campaign.failed_count" class="danger-text">
            <b>{{ formatNumber(campaign.failed_count) }}</b> failed
          </span>
          <span><b>{{ formatNumber(campaign.total_recipients) }}</b> recipients</span>
          <span class="campaign-when">
            <Icon name="clock" :size="11" />
            {{
              campaign.scheduled_at
                ? `Scheduled ${formatDate(campaign.scheduled_at)}`
                : relativeTime(campaign.created_at)
            }}
          </span>
        </div>
      </article>
    </div>

    <!-- Create -->
    <Modal
      v-model="createOpen"
      title="New broadcast"
      subtitle="Choose the audience, write the message and decide when it goes out."
      size="lg"
    >
      <div class="form-grid">
        <div class="field span-2">
          <label class="label">Bot <span class="req">*</span></label>
          <select v-model="form.bot_id" class="select">
            <option v-for="bot in bots" :key="bot.id" :value="bot.id">
              {{ bot.name }} · {{ formatNumber(bot.subscribers || 0) }} subscribers
            </option>
          </select>
        </div>

        <div class="field span-2">
          <label class="label">Campaign name <span class="req">*</span></label>
          <input
            v-model="form.name"
            class="input"
            placeholder="November product update"
            maxlength="160"
          />
        </div>

        <div class="field span-2">
          <label class="label">Audience</label>
          <div class="segmented">
            <button
              type="button"
              :class="{ active: form.segment_type === 'all' }"
              @click="form.segment_type = 'all'"
            >
              All subscribers
            </button>
            <button
              type="button"
              :class="{ active: form.segment_type === 'active' }"
              @click="form.segment_type = 'active'"
            >
              Recently active
            </button>
            <button
              type="button"
              :class="{ active: form.segment_type === 'tag' }"
              @click="form.segment_type = 'tag'"
            >
              By tag
            </button>
          </div>

          <div v-if="form.segment_type === 'active'" class="segment-extra">
            <span class="hint">Subscribers seen in the last</span>
            <input
              v-model.number="form.segment_days"
              class="input input-sm"
              type="number"
              min="1"
              max="3650"
              style="max-width: 90px"
            />
            <span class="hint">days.</span>
          </div>

          <div v-if="form.segment_type === 'tag'" class="segment-extra">
            <select v-model="form.segment_tag_id" class="select" style="max-width: 260px">
              <option :value="null" disabled>Choose a tag</option>
              <option v-for="tag in tags" :key="tag.id" :value="tag.id">{{ tag.name }}</option>
            </select>
            <span v-if="!tags.length" class="hint">
              This bot has no tags yet. Create them in the bot's Chats tab.
            </span>
          </div>
        </div>

        <div class="span-2">
          <div class="audience-preview">
            <div class="grow">
              <div class="audience-preview-title">Audience preview</div>
              <div class="hint">
                <template v-if="preview">
                  <b>{{ formatNumber(preview.count) }}</b> reachable subscribers
                  <span v-if="preview.sample.length">
                    · {{ preview.sample.map(platformName).join(', ') }}
                    <span v-if="preview.count > preview.sample.length">and more</span>
                  </span>
                </template>
                <template v-else>Check how many people will receive this message.</template>
              </div>
            </div>
            <button
              class="btn btn-secondary btn-sm"
              type="button"
              :disabled="previewing || (form.segment_type === 'tag' && !form.segment_tag_id)"
              @click="runPreview"
            >
              <span v-if="previewing" class="spinner" style="width: 12px; height: 12px"></span>
              <Icon v-else name="users" :size="14" />
              Preview
            </button>
          </div>
        </div>

        <div class="field span-2">
          <label class="label">Message <span class="req">*</span></label>
          <textarea
            v-model="form.message_text"
            class="textarea"
            rows="6"
            maxlength="20000"
            placeholder="Hi! We just shipped something new…"
          ></textarea>
          <div class="hint">
            {{ formatNumber(form.message_text.length) }} / 20000 characters. Long messages are
            split into multiple Telegram messages automatically.
          </div>
        </div>

        <div class="field span-2">
          <label class="checkbox">
            <input v-model="form.schedule" type="checkbox" />
            Schedule for later
          </label>
          <input
            v-if="form.schedule"
            v-model="form.scheduled_at"
            class="input mt-8"
            type="datetime-local"
          />
          <div v-if="form.schedule" class="hint">
            The audience is captured when the broadcast is created.
          </div>
        </div>
      </div>

      <div v-if="createError" class="banner banner--red mt-16" style="margin-bottom: 0">
        <Icon name="alert-circle" :size="16" />
        <div class="grow">{{ createError }}</div>
      </div>

      <template #footer>
        <button class="btn btn-secondary" type="button" :disabled="creating" @click="createOpen = false">
          Cancel
        </button>
        <button
          class="btn btn-primary"
          type="button"
          :disabled="!canCreate || creating"
          @click="createCampaign"
        >
          <span v-if="creating" class="spinner"></span>
          <Icon v-else :name="form.schedule ? 'calendar' : 'send'" :size="15" />
          {{ form.schedule ? 'Schedule broadcast' : 'Send broadcast' }}
        </button>
      </template>
    </Modal>

    <!-- Detail -->
    <Modal
      v-model="detailOpen"
      :title="detail?.name || 'Broadcast'"
      :subtitle="detail ? `${detail.bot_name} · ${segmentLabel(detail)}` : ''"
      size="lg"
      @update:model-value="!$event && closeDetail()"
    >
      <template v-if="detail">
        <div class="campaign-detail-head">
          <StatusBadge :status="detail.status" />
          <span class="hint">
            {{
              detail.scheduled_at
                ? `Goes out ${formatDate(detail.scheduled_at)}`
                : detail.completed_at
                  ? `Finished ${relativeTime(detail.completed_at)}`
                  : detail.started_at
                    ? `Started ${relativeTime(detail.started_at)}`
                    : 'Created ' + relativeTime(detail.created_at)
            }}
          </span>
          <span v-if="detailLoading" class="spinner" style="width: 13px; height: 13px"></span>
        </div>

        <div class="campaign-detail-stats">
          <div>
            <span class="k">Recipients</span>
            <span class="v">{{ formatNumber(detail.total_recipients) }}</span>
          </div>
          <div>
            <span class="k">Sent</span>
            <span class="v success-text">{{ formatNumber(detail.sent_count) }}</span>
          </div>
          <div>
            <span class="k">Failed</span>
            <span class="v danger-text">{{ formatNumber(detail.failed_count) }}</span>
          </div>
          <div>
            <span class="k">Remaining</span>
            <span class="v">{{ formatNumber(detail.pending_count) }}</span>
          </div>
        </div>

        <div class="progress mt-16">
          <div
            class="progress-bar"
            :class="{
              'progress-bar--red': detail.status === 'cancelled',
              'progress-bar--green': detail.status === 'completed'
            }"
            :style="{ width: `${detail.progress}%` }"
          ></div>
        </div>
        <div class="hint mt-8">{{ detail.progress }}% processed</div>

        <div class="message-preview mt-16">
          <div class="message-preview-label">Message</div>
          <div class="message-preview-text">{{ detail.message_text }}</div>
        </div>

        <div class="divider" style="margin: 20px 0 16px"></div>

        <div class="flex gap-8 wrap items-center mb-12">
          <div class="segmented">
            <button
              v-for="item in [
                { value: '', label: 'All' },
                { value: 'queued', label: 'In flight' },
                { value: 'sent', label: 'Sent' },
                { value: 'failed', label: 'Failed' },
                { value: 'cancelled', label: 'Cancelled' }
              ]"
              :key="item.value"
              type="button"
              :class="{ active: recipientFilter === item.value }"
              @click="recipientFilter = item.value; loadDetail()"
            >
              {{ item.label }}
            </button>
          </div>
          <div class="search-box grow" style="max-width: 260px">
            <Icon name="search" :size="14" />
            <input
              v-model="recipientSearch"
              class="input input-sm"
              placeholder="Find a recipient"
              @input="onRecipientSearch"
            />
          </div>
          <span class="hint" style="margin-left: auto">
            {{ formatNumber(recipientsTotal) }} total
          </span>
        </div>

        <div v-if="recipients.length" class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>Recipient</th>
                <th>Status</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recipients" :key="item.id">
                <td>
                  <div class="flex gap-8 items-center">
                    <Avatar :name="platformName(item.subscriber)" size="sm" />
                    <div style="min-width: 0">
                      <div class="recipient-name">{{ platformName(item.subscriber) }}</div>
                      <div class="hint">
                        {{ item.subscriber.username ? `@${item.subscriber.username}` : `#${item.telegram_id}` }}
                      </div>
                    </div>
                  </div>
                </td>
                <td><StatusBadge :status="item.status" /></td>
                <td class="hint">
                  {{ item.error || (item.sent_at ? formatDate(item.sent_at) : '—') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty" style="padding: 24px 0">
          <p>{{ detailLoading ? 'Loading recipients…' : 'No recipients match this filter.' }}</p>
        </div>
      </template>

      <template #footer>
        <button class="btn btn-secondary" type="button" @click="closeDetail">Close</button>
        <button
          v-if="detail && detail.status === 'scheduled'"
          class="btn btn-primary"
          type="button"
          :disabled="detailBusy"
          @click="sendNow"
        >
          <Icon name="send" :size="14" />
          Send now
        </button>
        <button
          v-if="detailActive"
          class="btn btn-danger-ghost"
          type="button"
          :disabled="detailBusy"
          @click="cancelCampaign"
        >
          <Icon name="stop" :size="14" />
          Cancel broadcast
        </button>
        <button
          v-if="detail && !detailActive"
          class="btn btn-danger-ghost"
          type="button"
          :disabled="detailBusy"
          @click="deleteCampaign"
        >
          <Icon name="trash" :size="14" />
          Delete
        </button>
      </template>
    </Modal>
  </div>
</template>
