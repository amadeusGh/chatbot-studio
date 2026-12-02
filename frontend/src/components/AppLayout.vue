<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import Icon from './Icon.vue'
import Avatar from './Avatar.vue'
import { useAuthStore } from '../stores/auth'
import { useSystemStore } from '../stores/system'
import { useToastStore } from '../stores/toast'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const system = useSystemStore()
const toast = useToastStore()

const menuOpen = ref(false)
let pollTimer = null

const nav = [
  { to: '/', label: 'Overview', icon: 'dashboard', exact: true },
  { to: '/bots', label: 'Bots', icon: 'bot' },
  { to: '/broadcasts', label: 'Broadcasts', icon: 'megaphone' },
  { to: '/activity', label: 'Activity', icon: 'activity' },
  { to: '/settings', label: 'Settings', icon: 'settings' }
]

const pageTitle = computed(() => route.meta.title || 'Overview')
const botCount = computed(() => system.settings?.counts?.bots || 0)
const worker = computed(() => system.worker)
const adminName = computed(() => auth.admin?.display_name || auth.admin?.username || 'Admin')

function logout() {
  auth.logout()
  system.reset()
  router.push('/login')
  toast.info('Signed out')
}

onMounted(async () => {
  if (!auth.admin) {
    try {
      await auth.fetchMe()
    } catch {
      /* handled by router guard */
    }
  }
  system.refresh(true)
  pollTimer = window.setInterval(() => system.refresh(), 30000)
})

onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
})

watch(
  () => route.fullPath,
  () => {
    menuOpen.value = false
  }
)
</script>

<template>
  <div class="app-shell">
    <div v-if="menuOpen" class="sidebar-overlay" @click="menuOpen = false"></div>

    <aside class="sidebar" :class="{ open: menuOpen }">
      <RouterLink to="/" class="sidebar-brand">
        <span class="brand-mark">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <rect x="3" y="6" width="18" height="12" rx="3" />
            <path d="M12 3v3" />
            <circle cx="9" cy="12" r="1" fill="currentColor" stroke="none" />
            <circle cx="15" cy="12" r="1" fill="currentColor" stroke="none" />
            <path d="M9 15.5h6" />
          </svg>
        </span>
        <span>
          <span class="brand-name">ChatBot Studio</span>
          <span class="brand-sub">Control room</span>
        </span>
      </RouterLink>

      <nav class="sidebar-nav">
        <div class="nav-section">Workspace</div>
        <RouterLink
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ 'nav-active': item.exact ? route.path === '/' : route.path.startsWith(item.to) }"
        >
          <Icon :name="item.icon" :size="17" />
          <span>{{ item.label }}</span>
          <span v-if="item.to === '/bots' && botCount" class="nav-count">{{ botCount }}</span>
        </RouterLink>
      </nav>

      <div class="sidebar-footer">
        <RouterLink to="/settings" class="worker-mini" :class="{ online: worker.online }">
          <span class="dot"></span>
          <span>{{ worker.online ? 'Worker online' : 'Worker offline' }}</span>
          <span v-if="system.queue.ai_queued" class="nav-count" style="margin-left: auto">
            {{ system.queue.ai_queued }}
          </span>
        </RouterLink>
        <div class="admin-mini">
          <Avatar :name="adminName" size="sm" />
          <div class="grow">
            <div class="name">{{ adminName }}</div>
            <div class="role">Administrator</div>
          </div>
          <button class="logout-btn" type="button" title="Sign out" @click="logout">
            <Icon name="logout" :size="15" />
          </button>
        </div>
      </div>
    </aside>

    <div class="main-wrap">
      <header class="topbar">
        <button class="btn btn-ghost btn-icon menu-btn" type="button" @click="menuOpen = true">
          <Icon name="menu" :size="18" />
        </button>
        <span class="topbar-title">{{ pageTitle }}</span>
        <div class="topbar-right">
          <span class="worker-chip" :class="{ online: worker.online }">
            <span class="dot"></span>
            {{ worker.online ? 'Worker online' : 'Worker offline' }}
          </span>
          <RouterLink to="/settings" class="btn btn-ghost btn-icon" title="Settings">
            <Icon name="settings" :size="17" />
          </RouterLink>
        </div>
      </header>

      <RouterView />
    </div>
  </div>
</template>
