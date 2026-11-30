<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import Modal from '../Modal.vue'
import EmptyState from '../EmptyState.vue'
import { api } from '../../lib/api'
import { formatDate, formatNumber } from '../../lib/format'
import { useToastStore } from '../../stores/toast'
import { useConfirmStore } from '../../stores/confirm'

const props = defineProps({
  bot: { type: Object, required: true }
})
const emit = defineEmits(['changed'])

const toast = useToastStore()
const confirm = useConfirmStore()

const files = ref([])
const totalChars = ref(0)
const maxFiles = ref(50)
const loading = ref(true)
const uploading = ref(false)
const dragging = ref(false)
const fileInput = ref(null)
const uploadError = ref('')

const editorOpen = ref(false)
const editorLoading = ref(false)
const editorSaving = ref(false)
const editorError = ref('')
const editing = ref(null)
const editor = ref({ filename: 'notes.md', content: '' })

const canAdd = computed(() => files.value.length < maxFiles.value)
const charsLabel = computed(() => formatNumber(totalChars.value))

async function load() {
  loading.value = true
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/context`)
    files.value = data.items
    totalChars.value = data.total_chars
    maxFiles.value = data.max_files
  } catch (err) {
    toast.error(err.message)
  } finally {
    loading.value = false
  }
}

function pickFiles() {
  if (!canAdd.value) {
    toast.error(`A bot can have at most ${maxFiles.value} context files`)
    return
  }
  fileInput.value?.click()
}

async function upload(fileList) {
  const chosen = Array.from(fileList || [])
  if (!chosen.length) return
  uploading.value = true
  uploadError.value = ''
  try {
    const formData = new FormData()
    chosen.forEach((file) => formData.append('files', file))
    const data = await api.upload(`/api/bots/${props.bot.id}/context/upload`, formData)
    toast.success(
      `${data.items.length} file${data.items.length === 1 ? '' : 's'} added to the bot's knowledge`
    )
    await load()
    emit('changed')
  } catch (err) {
    uploadError.value = err.message
    toast.error(err.message)
  } finally {
    uploading.value = false
    if (fileInput.value) fileInput.value.value = ''
  }
}

function onDrop(event) {
  dragging.value = false
  upload(event.dataTransfer?.files)
}

function openNew() {
  editing.value = null
  editor.value = { filename: 'notes.md', content: '' }
  editorError.value = ''
  editorOpen.value = true
}

async function openFile(file) {
  editing.value = file
  editor.value = { filename: file.filename, content: '' }
  editorError.value = ''
  editorOpen.value = true
  editorLoading.value = true
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/context/${file.id}`)
    editor.value = { filename: data.filename, content: data.content }
  } catch (err) {
    editorError.value = err.message
  } finally {
    editorLoading.value = false
  }
}

async function saveEditor() {
  if (!editor.value.content.trim()) {
    editorError.value = 'Content cannot be empty.'
    return
  }
  editorSaving.value = true
  editorError.value = ''
  try {
    if (editing.value) {
      await api.patch(`/api/bots/${props.bot.id}/context/${editing.value.id}`, {
        filename: editor.value.filename,
        content: editor.value.content
      })
      toast.success('Context file updated')
    } else {
      await api.post(`/api/bots/${props.bot.id}/context/text`, {
        filename: editor.value.filename || 'notes.md',
        content: editor.value.content
      })
      toast.success('Context note created')
    }
    editorOpen.value = false
    await load()
    emit('changed')
  } catch (err) {
    editorError.value = err.message
  } finally {
    editorSaving.value = false
  }
}

async function removeFile(file) {
  const ok = await confirm.ask({
    title: `Delete “${file.filename}”?`,
    message: 'This context file will no longer be included in the bot’s system prompt.',
    confirmLabel: 'Delete file'
  })
  if (!ok) return
  try {
    await api.delete(`/api/bots/${props.bot.id}/context/${file.id}`)
    toast.success('Context file deleted')
    await load()
    emit('changed')
  } catch (err) {
    toast.error(err.message)
  }
}

async function download(file) {
  try {
    const data = await api.get(`/api/bots/${props.bot.id}/context/${file.id}`)
    const blob = new Blob([data.content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = data.filename
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    URL.revokeObjectURL(url)
  } catch (err) {
    toast.error(err.message)
  }
}

onMounted(load)
watch(() => props.bot.id, load)
</script>

<template>
  <div>
    <div class="split-2">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Knowledge files</h3>
            <div class="sub">
              {{ files.length }} of {{ maxFiles }} files · {{ charsLabel }} characters
            </div>
          </div>
          <button class="btn btn-secondary btn-sm" type="button" @click="openNew">
            <Icon name="plus" :size="14" />
            New note
          </button>
        </div>
        <div class="card-body">
          <div
            class="dropzone"
            :class="{ dragging }"
            role="button"
            tabindex="0"
            @click="pickFiles"
            @keydown.enter.prevent="pickFiles"
            @keydown.space.prevent="pickFiles"
            @dragover.prevent="dragging = true"
            @dragleave.prevent="dragging = false"
            @drop.prevent="onDrop"
          >
            <Icon name="upload" :size="24" />
            <div class="title">
              {{ uploading ? 'Uploading…' : 'Drop files here or click to browse' }}
            </div>
            <div class="hint">Plain text or Markdown · .txt, .md · up to 1 MB each</div>
            <div v-if="!canAdd" class="hint" style="color: var(--amber); margin-top: 6px">
              File limit reached. Delete a file to add another.
            </div>
          </div>
          <input
            ref="fileInput"
            class="sr-only"
            type="file"
            accept=".txt,.md,.markdown,.text,.rst,text/plain,text/markdown"
            multiple
            @change="upload($event.target.files)"
          />

          <div v-if="uploadError" class="banner banner--red mt-12" style="margin-bottom: 0">
            <Icon name="alert-circle" :size="15" />
            <div class="grow">{{ uploadError }}</div>
          </div>

          <div v-if="loading" class="loading-block">
            <span class="spinner"></span>
            Loading files…
          </div>
          <div v-else-if="!files.length" class="empty" style="padding: 26px 10px">
            <div class="empty-icon"><Icon name="book" :size="22" /></div>
            <h4>No context yet</h4>
            <p>
              Upload product docs, FAQs or policies. The bot receives them with every AI request.
            </p>
          </div>
          <div v-else class="file-list mt-8">
            <div v-for="file in files" :key="file.id" class="file-row">
              <span class="file-icon"><Icon name="file" :size="16" /></span>
              <div class="grow">
                <div class="file-name">{{ file.filename }}</div>
                <div class="file-meta">
                  {{ formatNumber(file.char_count) }} chars · updated
                  {{ formatDate(file.updated_at, { time: false }) }}
                </div>
              </div>
              <div class="flex gap-4">
                <button
                  class="btn btn-ghost btn-icon btn-sm"
                  type="button"
                  title="Edit"
                  @click="openFile(file)"
                >
                  <Icon name="edit" :size="14" />
                </button>
                <button
                  class="btn btn-ghost btn-icon btn-sm"
                  type="button"
                  title="Download"
                  @click="download(file)"
                >
                  <Icon name="download" :size="14" />
                </button>
                <button
                  class="btn btn-ghost btn-icon btn-sm"
                  type="button"
                  title="Delete"
                  @click="removeFile(file)"
                >
                  <Icon name="trash" :size="14" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>How context is used</h3>
            <div class="sub">Every reply is grounded in these files</div>
          </div>
        </div>
        <div class="card-body">
          <div class="section-note">
            <div class="flex gap-6" style="margin-bottom: 6px">
              <Icon name="sparkles" :size="14" />
              <span class="strong">System prompt + knowledge</span>
            </div>
            <p>
              Files are concatenated after the bot’s system prompt. If the combined text exceeds
              the limit, it is truncated to
              <strong>{{ formatNumber(bot.context_max_chars) }}</strong> characters before it is sent
              to the provider.
            </p>
          </div>

          <div class="kv-list mt-16">
            <div class="kv">
              <span class="k">Files</span>
              <span class="v">{{ files.length }}</span>
            </div>
            <div class="kv">
              <span class="k">Total characters</span>
              <span class="v">{{ formatNumber(totalChars) }}</span>
            </div>
            <div class="kv">
              <span class="k">Context limit</span>
              <span class="v">{{ formatNumber(bot.context_max_chars) }}</span>
            </div>
            <div class="kv">
              <span class="k">History window</span>
              <span class="v">{{ bot.history_limit }} messages</span>
            </div>
            <div class="kv">
              <span class="k">AI provider</span>
              <span class="v">{{ bot.ai_configured ? 'Configured' : 'Not configured' }}</span>
            </div>
          </div>

          <div class="section-note flex gap-6 mt-16">
            <Icon name="info" :size="14" />
            <span>
              Context changes apply to the next AI reply. No restart is needed.
            </span>
          </div>
        </div>
      </div>
    </div>

    <Modal
      v-model="editorOpen"
      :title="editing ? `Edit ${editing.filename}` : 'New context note'"
      subtitle="Plain text or Markdown. Stored with the bot and included in its system prompt."
      size="lg"
    >
      <div class="field">
        <label class="label">Filename</label>
        <input v-model="editor.filename" class="input mono" maxlength="255" placeholder="notes.md" />
      </div>
      <div class="field">
        <label class="label">Content</label>
        <div v-if="editorLoading" class="loading-block"><span class="spinner"></span> Loading…</div>
        <textarea
          v-else
          v-model="editor.content"
          class="textarea mono"
          rows="16"
          placeholder="Paste product documentation, policies or FAQ content here…"
        ></textarea>
      </div>
      <div v-if="editorError" class="banner banner--red mt-12" style="margin-bottom: 0">
        <Icon name="alert-circle" :size="15" />
        <div class="grow">{{ editorError }}</div>
      </div>
      <template #footer>
        <button class="btn btn-secondary" type="button" @click="editorOpen = false">Cancel</button>
        <button
          class="btn btn-primary"
          type="button"
          :disabled="editorSaving || editorLoading"
          @click="saveEditor"
        >
          <span v-if="editorSaving" class="spinner"></span>
          <Icon v-else name="check" :size="15" />
          {{ editorSaving ? 'Saving…' : editing ? 'Save changes' : 'Create note' }}
        </button>
      </template>
    </Modal>
  </div>
</template>
