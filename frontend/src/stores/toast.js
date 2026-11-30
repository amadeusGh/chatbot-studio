import { ref } from 'vue'
import { defineStore } from 'pinia'

let nextId = 1

export const useToastStore = defineStore('toast', () => {
  const items = ref([])

  function remove(id) {
    items.value = items.value.filter((item) => item.id !== id)
  }

  function push(message, type = 'success', timeout = 4500) {
    const id = nextId++
    items.value.push({ id, message: String(message || ''), type })
    if (timeout > 0) {
      window.setTimeout(() => remove(id), timeout)
    }
    return id
  }

  function success(message) {
    return push(message, 'success')
  }

  function error(message) {
    return push(message, 'error', 6500)
  }

  function info(message) {
    return push(message, 'info')
  }

  return { items, push, success, error, info, remove }
})
