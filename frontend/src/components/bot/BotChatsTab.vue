<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import Avatar from '../Avatar.vue'
import EmptyState from '../EmptyState.vue'
import { api, buildQuery } from '../../lib/api'
import { formatDay, formatTime, messagePreview, relativeTime } from '../../lib/format'
import { useToastStore } from '../../stores/toast'
import { useConfirmStore } from '../../stores/confirm'

const props = defineProps({
  bot: { type: Object, required: true }
})
const emit = defineEmits(['changed'])

const route = useRoute()
const router = useRouter()
const toast = useToastStore()
const confirm = useConfirmStore()

const conversations = ref([])
const total = ref(0)
const page = ref(1)
const pages = ref(1)
const filter = ref(['all', 'needs_reply', 'archived'].includes(route.query.filter) ? route.query.filter : 'all')
const search = ref('')
const listLoading = ref(true)
const listError = ref('')

// Search messages modal
const searchModalOpen = ref(false)
const searchQuery = ref('')
const searchResults = ref([])
const searchTotal = ref(0)
const searchPage = ref(1)
const searchPages = ref(1)
const searchLoading = ref(false)
const searchError = ref('')

const selectedId = ref(null)
const conversation = ref(null)
const messages = ref([])
const hasMore = ref(false)
const loadingChat = ref(false)
const loadingOlder = ref(false)
const chatError = ref('')
const olderLoaded = ref(false)

const text = ref('')
const sending = ref(false)
const actionBusy = ref('')

const messagesEl = ref(null)
const listEl = ref(null)
let pollTimer = null
let searchTimer = null
let pollTick = 0

const isArchived = computed(() => Boolean(conversation.value?.is_archived))
const needsReply = computed(() => Boolean(conversation.value?.needs_reply))
const pendingJob = computed(() => conversation.value?.pending_job || null)
const botRunning = computed(() => props.bot.status === 'running')
const subscriber = computed(() => conversation.value?.subscriber || null)
const botTags = ref([])
const cannedResponses = ref([])
const tagModalOpen = ref(false)
const cannedModalOpen = ref(false)
const tagLoading = ref(false)
const cannedLoading = ref(false)
const newTagName = ref('')
const newTagColor = ref('#6366f1')
const newCannedTitle = ref('')
const newCannedText = ref('')

const rows = computed(() => {
  const result = []
  let lastDay = ''
  messages.value.forEach((message) => {
    const day = formatDay(message.created_at)
    if (day !== lastDay) {
      result.push({ type: 'day', key: `day-${message.id}`, label: day })
      lastDay = day
    }
    result.push({ type: 'message', key: message.id, message })
  })
  return result
})

const needsReplyCount = computed(() => {
  if (filter.value === 'needs_reply') return total.value
  return conversations.value.filter((item) => item.needs_reply).length
})

function statusIcon(status) {
  if (status === 'sent') return 'check-check'
  if (status === 'failed') return 'alert-circle'
  if (status === 'cancelled') return 'x'
  return 'clock'
}

function statusLabel(status) {
  if (status === 'sent') return 'Sent'
  if (status === 'failed') return 'Failed'
  if (status === 'cancelled') return 'Cancelled'
  if (status === 'sending') return 'Sending'
  return 'Queued'
}

function isNearBottom() {
  const element = messagesEl.value
  if (!element) return true
  return element.scrollHeight - element.scrollTop - element.clientHeight < 140
}

async function scrollToBottom(force = false) {
  await nextTick()
  const element = messagesEl.value
  if (!element) return
  if (force || isNearBottom()) {
    element.scrollTop = element.scrollHeight
  }
}

async function loadConversations({ silent = false } = {}) {
  if (!silent) listLoading.value = true
  listError.value = ''
  try {
    const query = buildQuery({
      filter: filter.value,
      page: page.value,
      page_size: 30,
      search: search.value.trim()
    })
    const data = await api.get(`/api/bots/${props.bot.id}/conversations${query}`)
    conversations.value = data.items
    total.value = data.total
    pages.value = data.pages
    if (silent) {
      if (selectedId.value) {
        const match = data.items.find((item) => item.id === selectedId.value)
        if (match) conversation.value = { ...conversation.value, ...match }
      }
    }
  } catch (err) {
    listError.value = err.message
    if (!silent) toast.error(err.message)
  } finally {
    if (!silent) listLoading.value = false
  }
}

function applyConversation(data) {
  const incoming = data.conversation
  if (!incoming) return
  conversation.value = incoming
  const index = conversations.value.findIndex((item) => item.id === incoming.id)
  if (index !== -1) conversations.value[index] = { ...conversations.value[index], ...incoming }

  const wasNearBottom = isNearBottom()
  if (!olderLoaded.value) {
    messages.value = data.messages
    hasMore.value = data.has_more
  } else {
    const map = new Map(messages.value.map((message) => [message.id, message]))
    data.messages.forEach((message) => map.set(message.id, message))
    messages.value = [...map.values()].sort((a, b) => a.id - b.id)
  }
  if (wasNearBottom) scrollToBottom(true)
}

async function loadConversation(id, { silent = false } = {}) {
  if (!id) return
  if (!silent) {
    loadingChat.value = true
    chatError.value = ''
  }
  try {
    const data = await api.get(`/api/conversations/${id}?limit=60`)
    if (selectedId.value !== id) return
    // Load tags and canned responses for this bot
    await Promise.all([loadTags(), loadCanned()])
    olderLoaded.value = false
    applyConversation(data)
  } catch (err) {
    chatError.value = err.message
    if (!silent) toast.error(err.message)
  } finally {
    if (!silent) loadingChat.value = false
  }
}

async function selectConversation(id, { syncRoute = true } = {}) {
  if (!id) return
  if (selectedId.value === id && conversation.value) return
  selectedId.value = id
  conversation.value = null
  messages.value = []
  hasMore.value = false
  olderLoaded.value = false
  chatError.value = ''
  if (syncRoute) {
    router.replace({
      query: { ...route.query, tab: 'chats', conversation: String(id), filter: filter.value }
    })
  }
  await loadConversation(id)
  scrollToBottom(true)
}

async function loadOlder() {
  if (!messages.value.length || loadingOlder.value) return
  loadingOlder.value = true
  const element = messagesEl.value
  const previousHeight = element ? element.scrollHeight : 0
  try {
    const data = await api.get(
      `/api/conversations/${selectedId.value}?limit=60&before_id=${messages.value[0].id}`
    )
    olderLoaded.value = true
    const map = new Map(messages.value.map((message) => [message.id, message]))
    data.messages.forEach((message) => map.set(message.id, message))
    messages.value = [...map.values()].sort((a, b) => a.id - b.id)
    hasMore.value = data.has_more
    await nextTick()
    if (element) element.scrollTop = element.scrollHeight - previousHeight
  } catch (err) {
    toast.error(err.message)
  } finally {
    loadingOlder.value = false
  }
}

async function refreshChat() {
  if (!selectedId.value) return
  try {
    const data = await api.get(`/api/conversations/${selectedId.value}?limit=60`)
    if (selectedId.value) applyConversation(data)
  } catch {
    /* keep the current view during transient failures */
  }
}

function changeFilter(value) {
  if (filter.value === value) return
  filter.value = value
  page.value = 1
  loadConversations()
  router.replace({ query: { ...route.query, tab: 'chats', filter: value } })
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    page.value = 1
    loadConversations()
  }, 300)
}

function changePage(delta) {
  const next = page.value + delta
  if (next < 1 || next > pages.value) return
  page.value = next
  loadConversations()
  if (listEl.value) listEl.value.scrollTop = 0
}

async function send() {
  const value = text.value.trim()
  if (!value || sending.value || !selectedId.value) return
  sending.value = true
  try {
    const data = await api.post(`/api/conversations/${selectedId.value}/messages`, { text: value })
    text.value = ''
    const exists = messages.value.some((message) => message.id === data.message.id)
    if (!exists) messages.value.push(data.message)
    conversation.value = data.conversation
    const index = conversations.value.findIndex((item) => item.id === data.conversation.id)
    if (index !== -1) {
      conversations.value[index] = { ...conversations.value[index], ...data.conversation }
    }
    toast.success('Reply queued')
    scrollToBottom(true)
    emit('changed')
  } catch (err) {
    toast.error(err.message)
  } finally {
    sending.value = false
  }
}

async function retryAi() {
  if (!selectedId.value) return
  actionBusy.value = 'retry'
  try {
    await api.post(`/api/conversations/${selectedId.value}/retry-ai`)
    toast.success('AI reply queued')
    conversation.value = { ...conversation.value, needs_reply: true }
    emit('changed')
  } catch (err) {
    toast.error(err.message)
  } finally {
    actionBusy.value = ''
  }
}

async function resolveChat() {
  if (!selectedId.value) return
  actionBusy.value = 'resolve'
  try {
    const data = await api.post(`/api/conversations/${selectedId.value}/resolve`)
    if (data.conversation) conversation.value = { ...conversation.value, ...data.conversation }
    else conversation.value = { ...conversation.value, needs_reply: false }
    toast.success('Marked as resolved')
    loadConversations({ silent: true })
    emit('changed')
  } catch (err) {
    toast.error(err.message)
  } finally {
    actionBusy.value = ''
  }
}

async function toggleArchive() {
  if (!selectedId.value) return
  const archive = !isArchived.value
  if (archive) {
    const ok = await confirm.ask({
      title: 'Archive this conversation?',
      message:
        'It will be hidden from the main chat list. You can restore it from the Archived filter at any time.',
      confirmLabel: 'Archive'
    })
    if (!ok) return
  }
  actionBusy.value = 'archive'
  try {
    const data = await api.patch(`/api/conversations/${selectedId.value}`, { is_archived: archive })
    if (data.conversation) conversation.value = { ...conversation.value, ...data.conversation }
    else conversation.value = { ...conversation.value, is_archived: archive }
    toast.success(archive ? 'Conversation archived' : 'Conversation restored')
    if (archive && filter.value !== 'archived') {
      selectedId.value = null
      conversation.value = null
      messages.value = []
      router.replace({ query: { ...route.query, tab: 'chats', filter: filter.value } })
    }
    loadConversations({ silent: true })
    emit('changed')
  } catch (err) {
    toast.error(err.message)
  } finally {
    actionBusy.value = ''
  }
}

async function poll() {
  pollTick += 1
  if (selectedId.value) await refreshChat()
  if (pollTick % 2 === 0) await loadConversations({ silent: true })
}

function onComposerKeydown(event) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    send()
  }
}

watch(
  () => route.query.conversation,
  (value) => {
    const id = Number(value)
    if (Number.isFinite(id) && id > 0 && id !== selectedId.value) {
      selectConversation(id, { syncRoute: false })
    }
  }
)

watch(
  () => props.bot.id,
  async () => {
    selectedId.value = null
    conversation.value = null
    messages.value = []
    page.value = 1
    await loadConversations()
    const fromQuery = Number(route.query.conversation)
    if (fromQuery && conversations.value.some((item) => item.id === fromQuery)) {
      await selectConversation(fromQuery, { syncRoute: false })
    } else if (conversations.value.length) {
      await selectConversation(conversations.value[0].id)
    }
  }
)

onMounted(async () => {
  await loadConversations()
  const fromQuery = Number(route.query.conversation)
  if (fromQuery && Number.isFinite(fromQuery)) {
    await selectConversation(fromQuery, { syncRoute: false })
  } else if (conversations.value.length) {
    await selectConversation(conversations.value[0].id)
  }
  pollTimer = window.setInterval(poll, 5000)
})

onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
  if (searchTimer) window.clearTimeout(searchTimer)
})

// Tags
async function loadTags() {
  tagLoading.value = true
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/tags`)
    botTags.value = data.items
  } catch (err) {
    toast.error(err.message)
  } finally {
    tagLoading.value = false
  }
}

async function createTag() {
  const name = newTagName.value.trim()
  if (!name) return
  try {
    await api.post(`/api/bots/${props.bot.id}/tags`, { name, color: newTagColor.value })
    newTagName.value = ''
    newTagColor.value = '#6366f1'
    await loadTags()
    toast.success('Tag created')
  } catch (err) {
    toast.error(err.message)
  }
}

async function deleteTag(tagId) {
  try {
    await api.delete(`/api/bots/${props.bot.id}/tags/${tagId}`)
    await loadTags()
    toast.success('Tag deleted')
  } catch (err) {
    toast.error(err.message)
  }
}

async function toggleTag(conversationId, tagId, assigned) {
  try {
    if (assigned) {
      await api.delete(`/api/bots/${props.bot.id}/conversations/${conversationId}/tags/${tagId}`)
    } else {
      await api.post(`/api/bots/${props.bot.id}/conversations/${conversationId}/tags/${tagId}`)
    }
    // Reload conversation to get updated tags
    if (selectedId.value === conversationId) await loadConversation(conversationId, { silent: true })
    loadConversations({ silent: true })
  } catch (err) {
    toast.error(err.message)
  }
}

// Canned Responses
async function loadCanned() {
  cannedLoading.value = true
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/canned`)
    cannedResponses.value = data.items
  } catch (err) {
    toast.error(err.message)
  } finally {
    cannedLoading.value = false
  }
}

async function createCanned() {
  const title = newCannedTitle.value.trim()
  if (!title) return
  try {
    await api.post(`/api/bots/${props.bot.id}/canned`, { title, text: newCannedText.value })
    newCannedTitle.value = ''
    newCannedText.value = ''
    await loadCanned()
    toast.success('Quick reply created')
  } catch (err) {
    toast.error(err.message)
  }
}

async function deleteCanned(itemId) {
  try {
    await api.delete(`/api/bots/${props.bot.id}/canned/${itemId}`)
    await loadCanned()
    toast.success('Quick reply deleted')
  } catch (err) {
    toast.error(err.message)
  }
}

function insertCanned(text) {
  text.value = text
  send()
}

// Search Messages
async function searchMessages() {
  if (!searchQuery.value.trim()) return
  searchLoading.value = true
  searchError.value = ''
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/messages/search`, {
      q: searchQuery.value,
      page: searchPage.value,
      page_size: 20
    })
    searchResults.value = data.items
    searchTotal.value = data.total
    searchPages.value = data.pages
  } catch (err) {
    searchError.value = err.message
  } finally {
    searchLoading.value = false
  }
}

function openSearchModal() {
  searchModalOpen.value = true
  searchQuery.value = ''
  searchResults.value = []
  searchPage.value = 1
}

function searchPageChange(delta) {
  const next = searchPage.value + delta
  if (next < 1 || next > searchPages.value) return
  searchPage.value = next
  searchMessages()
}

// Webhook test
async function testWebhook() {
  try {
    const data = await api.post(`/api/bots/${props.bot.id}/webhook/test`, {})
    toast.success('Webhook test succeeded')
    return data
  } catch (err) {
    toast.error(err.message)
    throw err
  }
}
</script>

<template>
  <div class="chat-layout">
    <aside class="conv-pane">
      <div class="conv-pane-head">
        <div class="search-box">
          <Icon name="search" :size="15" />
          <input
            v-model="search"
            class="input"
            placeholder="Search people or messages"
            @input="onSearch"
          />
        </div>
        <div class="conv-filters">
          <button type="button" :class="{ active: filter === 'all' }" @click="changeFilter('all')">
            All
          </button>
          <button
            type="button"
            :class="{ active: filter === 'needs_reply' }"
            @click="changeFilter('needs_reply')"
          >
            Needs reply
            <span v-if="needsReplyCount && filter === 'needs_reply'">· {{ needsReplyCount }}</span>
          </button>
          <button
            type="button"
            :class="{ active: filter === 'archived' }"
            @click="changeFilter('archived')"
          >
            Archived
          </button>
        </div>
        <div class="conv-actions">
          <button type="button" class="btn btn-ghost btn-icon btn-sm" title="Search messages" @click="openSearchModal">
            <Icon name="search" :size="14" />
          </button>
        </div>
      </div>

      <div ref="listEl" class="conv-list">
        <div v-if="listLoading" class="loading-block"><span class="spinner"></span> Loading chats…</div>
        <div v-else-if="listError" class="empty" style="padding: 28px 16px">
          <div class="empty-icon"><Icon name="alert-circle" :size="22" /></div>
          <h4>Could not load chats</h4>
          <p>{{ listError }}</p>
          <button class="btn btn-secondary btn-sm mt-8" type="button" @click="loadConversations()">
            Try again
          </button>
        </div>
        <div v-else-if="!conversations.length" class="empty" style="padding: 34px 16px">
          <div class="empty-icon"><Icon name="message" :size="22" /></div>
          <h4>{{ search ? 'No matches' : filter === 'needs_reply' ? 'Nothing waiting' : 'No conversations yet' }}</h4>
          <p v-if="search">No conversation matches “{{ search }}”.</p>
          <p v-else-if="filter === 'needs_reply'">Every message has a reply.</p>
          <p v-else-if="filter === 'archived'">Archived conversations will appear here.</p>
          <p v-else>
            Conversations appear as soon as subscribers message the bot. Make sure the bot is
            running.
          </p>
        </div>
        <template v-else>
          <button
            v-for="item in conversations"
            :key="item.id"
            type="button"
            class="conv-item"
            :class="{ active: selectedId === item.id }"
            @click="selectConversation(item.id)"
          >
            <Avatar :name="item.subscriber.name" size="sm" />
            <div class="conv-main">
              <div class="conv-top">
                <span class="conv-name">{{ item.subscriber.name }}</span>
                <span class="conv-time">{{ relativeTime(item.last_message_at) }}</span>
              </div>
              <div class="conv-preview" :class="{ unread: item.needs_reply }">
                <span v-if="item.last_message?.direction === 'outbound'" class="muted">You: </span>
                {{ messagePreview(item.last_message?.text, 44) }}
              </div>
              <div v-if="item.pending_job" class="tiny" style="color: var(--accent); margin-top: 3px">
                AI is composing a reply…
              </div>
            </div>
            <span v-if="item.needs_reply" class="unread-dot"></span>
          </button>
        </template>
      </div>

      <div v-if="pages > 1" class="conv-load-more">
        <div class="flex center gap-8">
          <button
            class="btn btn-ghost btn-sm"
            type="button"
            :disabled="page <= 1"
            @click="changePage(-1)"
          >
            <Icon name="chevron-left" :size="13" /> Prev
          </button>
          <span class="tiny muted">{{ page }} / {{ pages }}</span>
          <button
            class="btn btn-ghost btn-sm"
            type="button"
            :disabled="page >= pages"
            @click="changePage(1)"
          >
            Next <Icon name="chevron-right" :size="13" />
          </button>
        </div>
      </div>
    </aside>

    <section class="chat-pane">
      <template v-if="conversation && subscriber">
        <div class="chat-head">
          <Avatar :name="subscriber.name" />
          <div>
            <div class="chat-name flex gap-6">
              {{ subscriber.name }}
              <span v-if="isArchived" class="badge badge--gray">Archived</span>
              <span v-if="needsReply" class="badge badge--amber">Needs reply</span>
            </div>
            <div class="chat-sub">
              <span v-if="subscriber.username">@{{ subscriber.username }} · </span>
              ID {{ subscriber.telegram_id }} · {{ subscriber.message_count || 0 }} messages
            </div>
          </div>
          <div class="chat-head-actions">
            <button
              v-if="needsReply && bot.ai_configured"
              class="btn btn-secondary btn-sm"
              type="button"
              :disabled="actionBusy === 'retry'"
              @click="retryAi"
            >
              <span v-if="actionBusy === 'retry'" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="sparkles" :size="13" />
              Retry AI
            </button>
            <button
              v-if="needsReply"
              class="btn btn-secondary btn-sm"
              type="button"
              :disabled="actionBusy === 'resolve'"
              @click="resolveChat"
            >
              <span v-if="actionBusy === 'resolve'" class="spinner" style="width: 13px; height: 13px"></span>
              <Icon v-else name="check" :size="13" />
              Resolve
            </button>
            <button
              class="btn btn-ghost btn-icon btn-sm"
              type="button"
              :disabled="actionBusy === 'archive'"
              :title="isArchived ? 'Restore conversation' : 'Archive conversation'"
              @click="toggleArchive"
            >
              <Icon :name="isArchived ? 'refresh' : 'archive'" :size="14" />
            </button>
            <button
              class="btn btn-ghost btn-icon btn-sm"
              type="button"
              :title="'Tags'"
              @click="tagModalOpen = true"
            >
              <Icon name="tag" :size="14" />
            </button>
            <button
              class="btn btn-ghost btn-icon btn-sm"
              type="button"
              :title="'Quick replies'"
              @click="cannedModalOpen = true"
            >
              <Icon name="message" :size="14" />
            </button>
          </div>
        </div>
        <!-- Tags for conversation -->
        <div v-if="conversation?.tags?.length" class="chat-tags flex gap-4 wrap mt-8">
          <span
            v-for="tag in conversation.tags"
            :key="tag.id"
            class="badge"
            :style="{ background: tag.color + '20', color: tag.color, borderColor: tag.color }"
          >
            {{ tag.name }}
          </span>
        </div>

        <div v-if="needsReply && !pendingJob" class="chat-notice">
          <Icon name="alert-triangle" :size="14" />
          <span>
            Waiting for a reply.
            <template v-if="!bot.ai_configured">
              AI is not configured for this bot, so reply manually.
            </template>
            <template v-else>
              The AI reply may have failed — retry it or answer manually below.
            </template>
          </span>
          <button
            v-if="bot.ai_configured"
            class="btn-link"
            type="button"
            style="margin-left: auto"
            @click="retryAi"
          >
            Retry AI
          </button>
        </div>
        <div v-else-if="pendingJob" class="chat-notice" style="background: var(--blue-soft); color: #1e40af">
          <span class="spinner" style="width: 13px; height: 13px"></span>
          <span>
            AI is composing a reply
            <template v-if="pendingJob.attempts">· attempt {{ pendingJob.attempts }}</template>
          </span>
        </div>
        <div v-else-if="!botRunning" class="chat-notice">
          <Icon name="wifi-off" :size="14" />
          <span>
            This bot is not running. Replies are queued and will be delivered after you start it.
          </span>
        </div>

        <div ref="messagesEl" class="messages">
          <div v-if="loadingChat" class="loading-block"><span class="spinner"></span> Loading messages…</div>
          <div v-else-if="chatError" class="empty">
            <div class="empty-icon"><Icon name="alert-circle" :size="22" /></div>
            <h4>Could not load this conversation</h4>
            <p>{{ chatError }}</p>
            <button class="btn btn-secondary btn-sm mt-8" type="button" @click="loadConversation(selectedId)">
              Try again
            </button>
          </div>
          <template v-else>
            <div v-if="hasMore" class="center">
              <button class="btn btn-ghost btn-sm" type="button" :disabled="loadingOlder" @click="loadOlder">
                <span v-if="loadingOlder" class="spinner" style="width: 13px; height: 13px"></span>
                <Icon v-else name="chevron-up" :size="13" />
                Load earlier messages
              </button>
            </div>
            <div v-if="!messages.length" class="chat-empty">
              <EmptyState
                icon="message"
                title="No messages yet"
                text="Send the first message to this subscriber as the bot."
              />
            </div>
            <template v-for="row in rows" :key="row.key">
              <div v-if="row.type === 'day'" class="messages-day">{{ row.label }}</div>
              <div
                v-else
                class="msg"
                :class="[
                  row.message.direction === 'inbound' ? 'msg--in' : 'msg--out',
                  { admin: row.message.sender === 'admin' }
                ]"
              >
                <div class="bubble">
                  <span v-if="row.message.ai_generated" class="ai-tag" style="margin-right: 5px">AI</span>{{ row.message.text }}
                </div>
                <div class="msg-meta">
                  <span>{{ formatTime(row.message.created_at) }}</span>
                  <span v-if="row.message.sender === 'admin'">Admin</span>
                  <span
                    v-if="row.message.direction === 'outbound'"
                    class="bubble-status"
                    :class="{ failed: row.message.status === 'failed' }"
                  >
                    <Icon :name="statusIcon(row.message.status)" :size="11" />
                    {{ statusLabel(row.message.status) }}
                  </span>
                </div>
                <div v-if="row.message.error" class="msg-error">{{ row.message.error }}</div>
              </div>
            </template>
          </template>
        </div>

        <div class="composer">
          <div class="composer-box">
            <textarea
              v-model="text"
              rows="1"
              placeholder="Reply as the bot…"
              :disabled="sending"
              @keydown="onComposerKeydown"
            ></textarea>
            <button
              class="btn btn-primary btn-icon"
              type="button"
              :disabled="!text.trim() || sending"
              title="Send message"
              @click="send"
            >
              <span v-if="sending" class="spinner" style="width: 15px; height: 15px"></span>
              <Icon v-else name="send" :size="16" />
            </button>
          </div>
          <div class="composer-foot">
            <span>Enter to send · Shift+Enter for a new line</span>
            <span v-if="!botRunning">Queued until the bot runs</span>
          </div>
        </div>
      </template>

      <div v-else class="chat-empty">
        <EmptyState
          icon="message"
          title="Select a conversation"
          text="Pick a subscriber on the left to read the full history, retry an AI reply or answer manually."
        />
      </div>
    </section>

    <!-- Search messages modal -->
    <Teleport to="body">
      <div v-if="searchModalOpen" class="modal-backdrop" @click.self="searchModalOpen = false">
        <div class="modal" style="min-width: 560px; max-width: 680px">
          <div class="modal-header">
            <h3>Search messages</h3>
            <button type="button" class="btn btn-ghost btn-icon btn-sm" @click="searchModalOpen = false">
              <Icon name="x" :size="16" />
            </button>
          </div>
          <div class="modal-body">
            <div class="flex gap-8 mb-16">
              <input
                v-model="searchQuery"
                class="input"
                placeholder="Search message text…"
                @keydown.enter="searchMessages"
              />
              <button class="btn btn-primary" type="button" :disabled="!searchQuery.trim() || searchLoading" @click="searchMessages">
                <span v-if="searchLoading" class="spinner"></span>
                <Icon v-else name="search" :size="15" />
                Search
              </button>
            </div>
            <div v-if="searchError" class="empty" style="padding: 20px">
              <p>{{ searchError }}</p>
            </div>
            <div v-else-if="searchResults.length" class="search-results">
              <div class="tiny muted mb-8">{{ searchTotal }} message{{ searchTotal === 1 ? '' : 's' }} found</div>
              <div
                v-for="result in searchResults"
                :key="result.id"
                class="search-result-item"
              >
                <div class="flex gap-8 mb-4">
                  <span class="badge" :class="result.direction === 'inbound' ? 'badge--blue' : 'badge--green'">
                    {{ result.direction }}
                  </span>
                  <span class="badge badge--gray">{{ result.sender }}</span>
                  <span class="tiny muted">{{ new Date(result.created_at).toLocaleString() }}</span>
                  <button
                    v-if="result.conversation"
                    class="btn btn-ghost btn-sm"
                    type="button"
                    style="margin-left: auto"
                    @click="searchModalOpen = false; selectConversation(result.conversation.id)"
                  >
                    Go to chat <Icon name="arrow-right" :size="12" />
                  </button>
                </div>
                <div v-if="result.conversation?.subscriber" class="tiny strong mb-4">
                  {{ result.conversation.subscriber.name }}
                  <span v-if="result.conversation.subscriber.username" class="muted">@{{ result.conversation.subscriber.username }}</span>
                </div>
                <div class="search-snippet">{{ result.text }}</div>
              </div>
            </div>
            <div v-else-if="searchQuery && !searchLoading" class="empty" style="padding: 20px">
              <div class="empty-icon"><Icon name="search" :size="22" /></div>
              <h4>No messages found</h4>
              <p>Try different keywords.</p>
            </div>
            <div v-else class="empty" style="padding: 20px">
              <p>Enter a keyword to search all messages for this bot.</p>
            </div>
            <div v-if="searchPages > 1" class="flex center gap-8 mt-16">
              <button class="btn btn-ghost btn-sm" type="button" :disabled="searchPage <= 1" @click="searchPageChange(-1)">
                <Icon name="chevron-left" :size="13" /> Prev
              </button>
              <span class="tiny muted">{{ searchPage }} / {{ searchPages }}</span>
              <button class="btn btn-ghost btn-sm" type="button" :disabled="searchPage >= searchPages" @click="searchPageChange(1)">
                Next <Icon name="chevron-right" :size="13" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Tags modal -->
    <Teleport to="body">
      <div v-if="tagModalOpen" class="modal-backdrop" @click.self="tagModalOpen = false">
        <div class="modal">
          <div class="modal-header">
            <h3>Tags</h3>
            <button type="button" class="btn btn-ghost btn-icon btn-sm" @click="tagModalOpen = false">
              <Icon name="x" :size="16" />
            </button>
          </div>
          <div class="modal-body">
            <!-- Create tag -->
            <div class="flex gap-8 mb-16">
              <input
                v-model="newTagName"
                class="input"
                placeholder="Tag name (e.g. VIP, Bug, Billing)"
                @keydown.enter="createTag"
              />
              <input
                v-model="newTagColor"
                type="color"
                title="Tag color"
                style="width: 40px; height: 38px; border: 1px solid var(--border); border-radius: 6px; cursor: pointer"
              />
              <button class="btn btn-primary" type="button" :disabled="!newTagName.trim()" @click="createTag">
                <Icon name="plus" :size="14" /> Add
              </button>
            </div>
            <!-- Apply to current conversation -->
            <div v-if="conversation" class="mb-16">
              <div class="label mb-8">Apply to this conversation</div>
              <div class="flex gap-6 wrap">
                <button
                  v-for="tag in botTags"
                  :key="tag.id"
                  class="btn btn-sm"
                  :style="{
                    background: tag.color + '20',
                    color: tag.color,
                    borderColor: tag.color,
                    border: '1px solid'
                  }"
                  type="button"
                  @click="toggleTag(conversation.id, tag.id, conversation.tags?.some(t => t.id === tag.id))"
                >
                  <Icon :name="conversation.tags?.some(t => t.id === tag.id) ? 'check' : 'plus'" :size="12" />
                  {{ tag.name }}
                </button>
                <span v-if="!botTags.length" class="tiny muted">Create a tag above to label this conversation.</span>
              </div>
            </div>
            <div v-else class="mb-16">
              <div class="tiny muted">Select a conversation on the left to apply tags.</div>
            </div>
            <hr style="border: none; border-top: 1px solid var(--border); margin: 16px 0" />
            <!-- Existing tags list -->
            <div class="label mb-8">All tags for this bot</div>
            <div v-if="botTags.length" class="flex gap-6 wrap">
              <span
                v-for="tag in botTags"
                :key="tag.id"
                class="badge"
                :style="{ background: tag.color + '20', color: tag.color }"
              >
                {{ tag.name }}
                <button type="button" style="background: none; border: none; cursor: pointer; padding: 0 0 0 4px; color: inherit" @click="deleteTag(tag.id)">
                  <Icon name="x" :size="11" />
                </button>
              </span>
            </div>
            <div v-else class="tiny muted">No tags created yet.</div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Canned responses modal -->
    <Teleport to="body">
      <div v-if="cannedModalOpen" class="modal-backdrop" @click.self="cannedModalOpen = false">
        <div class="modal" style="min-width: 560px">
          <div class="modal-header">
            <h3>Quick replies</h3>
            <button type="button" class="btn btn-ghost btn-icon btn-sm" @click="cannedModalOpen = false">
              <Icon name="x" :size="16" />
            </button>
          </div>
          <div class="modal-body">
            <!-- Create -->
            <div class="field">
              <label class="label">New quick reply</label>
              <input
                v-model="newCannedTitle"
                class="input"
                placeholder="Title (e.g. Greeting, Apology)"
                style="margin-bottom: 8px"
              />
              <textarea
                v-model="newCannedText"
                class="textarea"
                rows="3"
                placeholder="Response text…"
              ></textarea>
              <button
                class="btn btn-primary btn-sm mt-8"
                type="button"
                :disabled="!newCannedTitle.trim()"
                @click="createCanned"
              >
                <Icon name="plus" :size="14" /> Save quick reply
              </button>
            </div>
            <hr style="border: none; border-top: 1px solid var(--border); margin: 16px 0" />
            <div class="label mb-8">Available quick replies</div>
            <div v-if="cannedResponses.length">
              <div
                v-for="item in cannedResponses"
                :key="item.id"
                class="canned-item"
              >
                <div class="flex between gap-8">
                  <div class="strong">{{ item.title }}</div>
                  <div class="flex gap-4">
                    <button
                      class="btn btn-secondary btn-sm"
                      type="button"
                      :disabled="!conversation"
                      title="Use this reply in the current conversation"
                      @click="text = item.text; cannedModalOpen = false"
                    >
                      <Icon name="send" :size="12" /> Use
                    </button>
                    <button
                      class="btn btn-ghost btn-icon btn-sm"
                      type="button"
                      title="Delete"
                      @click="deleteCanned(item.id)"
                    >
                      <Icon name="trash" :size="13" />
                    </button>
                  </div>
                </div>
                <div class="tiny muted truncate mt-4">{{ item.text || '(empty)' }}</div>
              </div>
            </div>
            <div v-else class="tiny muted">No quick replies yet. Create one above.</div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
