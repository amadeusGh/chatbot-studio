import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '../lib/api'

export const useSystemStore = defineStore('system', () => {
  const settings = ref(null)
  const loading = ref(false)
  const loadedAt = ref(0)
  const error = ref('')

  const worker = computed(() => settings.value?.worker || { online: false })
  const queue = computed(
    () => settings.value?.queue || { ai_queued: 0, outbox_queued: 0, ai_failed_24h: 0 }
  )
  const workerOnline = computed(() => Boolean(worker.value.online))

  async function refresh(force = false) {
    if (loading.value) return settings.value
    if (!force && Date.now() - loadedAt.value < 8000) return settings.value
    loading.value = true
    error.value = ''
    try {
      settings.value = await api.get('/api/settings')
      loadedAt.value = Date.now()
    } catch (err) {
      error.value = err.message
    } finally {
      loading.value = false
    }
    return settings.value
  }

  function reset() {
    settings.value = null
    loadedAt.value = 0
    error.value = ''
  }

  return { settings, loading, loadedAt, error, worker, queue, workerOnline, refresh, reset }
})
