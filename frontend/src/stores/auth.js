import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, clearToken, getToken, setToken } from '../lib/api'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(getToken())
  const admin = ref(null)
  const loading = ref(false)
  const ready = ref(false)

  const isAuthenticated = computed(() => Boolean(token.value))
  const displayName = computed(() => admin.value?.display_name || admin.value?.username || 'Admin')

  async function login(username, password) {
    loading.value = true
    try {
      const data = await api.post(
        '/api/auth/login',
        { username, password },
        { skipAuthRedirect: true }
      )
      setToken(data.token)
      token.value = data.token
      admin.value = data.admin
      ready.value = true
      return data
    } finally {
      loading.value = false
    }
  }

  async function fetchMe() {
    if (!token.value) return null
    try {
      admin.value = await api.get('/api/auth/me')
      ready.value = true
      return admin.value
    } catch (error) {
      if (error.status === 401) {
        logout()
      }
      throw error
    }
  }

  function logout() {
    clearToken()
    token.value = ''
    admin.value = null
    ready.value = false
  }

  return {
    token,
    admin,
    loading,
    ready,
    isAuthenticated,
    displayName,
    login,
    fetchMe,
    logout
  }
})
