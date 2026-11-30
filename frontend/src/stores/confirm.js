import { reactive } from 'vue'
import { defineStore } from 'pinia'

export const useConfirmStore = defineStore('confirm', () => {
  const state = reactive({
    open: false,
    title: '',
    message: '',
    confirmLabel: 'Confirm',
    cancelLabel: 'Cancel',
    tone: 'danger'
  })

  let resolver = null

  function ask(options = {}) {
    state.open = true
    state.title = options.title || 'Are you sure?'
    state.message = options.message || ''
    state.confirmLabel = options.confirmLabel || 'Confirm'
    state.cancelLabel = options.cancelLabel || 'Cancel'
    state.tone = options.tone || 'danger'
    return new Promise((resolve) => {
      resolver = resolve
    })
  }

  function answer(value) {
    state.open = false
    if (resolver) {
      resolver(value)
      resolver = null
    }
  }

  return { state, ask, answer }
})
