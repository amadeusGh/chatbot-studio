<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { useAuthStore } from '../stores/auth'
import { useToastStore } from '../stores/toast'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const toast = useToastStore()

const username = ref('admin')
const password = ref('')
const showPassword = ref(false)
const error = ref('')

async function submit() {
  error.value = ''
  if (!username.value.trim() || !password.value) {
    error.value = 'Enter your username and password.'
    return
  }
  try {
    await auth.login(username.value.trim(), password.value)
    toast.success('Welcome back')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.push(redirect)
  } catch (err) {
    error.value = err.message || 'Sign in failed'
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-brand">
      <div class="login-brand-top">
        <span class="brand-mark">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <rect x="3" y="6" width="18" height="12" rx="3" />
            <path d="M12 3v3" />
            <circle cx="9" cy="12" r="1" fill="currentColor" stroke="none" />
            <circle cx="15" cy="12" r="1" fill="currentColor" stroke="none" />
            <path d="M9 15.5h6" />
          </svg>
        </span>
        <div>
          <div class="brand-name">TeleBot Studio</div>
          <div class="brand-sub">Control room</div>
        </div>
      </div>

      <div class="login-hero">
        <h1>Your AI Telegram bots, <span>under control.</span></h1>
        <p>
          Launch assistants on polling or webhooks, ground them in your own documents and step
          into any conversation when a human touch is needed.
        </p>
        <div class="login-features">
          <div class="login-feature">
            <span class="fi"><Icon name="zap" :size="14" /></span>
            <span>Reliable reply queue that survives restarts and provider outages</span>
          </div>
          <div class="login-feature">
            <span class="fi"><Icon name="book" :size="14" /></span>
            <span>Context files and system prompts managed per bot</span>
          </div>
          <div class="login-feature">
            <span class="fi"><Icon name="message" :size="14" /></span>
            <span>Read every subscriber chat and reply as the bot</span>
          </div>
        </div>
      </div>

      <div class="login-foot">Vue 3 · FastAPI · SQLite — self-hosted and private</div>
    </section>

    <section class="login-form-side">
      <div class="login-card">
        <h2>Sign in to the control room</h2>
        <p class="login-sub">Manage bots, conversations and the reply queue.</p>

        <form @submit.prevent="submit">
          <div class="field">
            <label class="label" for="username">Username</label>
            <input
              id="username"
              v-model="username"
              class="input"
              autocomplete="username"
              placeholder="admin"
              autofocus
            />
          </div>
          <div class="field">
            <label class="label" for="password">Password</label>
            <div class="input-wrap">
              <input
                id="password"
                v-model="password"
                class="input"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                placeholder="Your password"
              />
              <button
                type="button"
                class="input-action"
                :aria-label="showPassword ? 'Hide password' : 'Show password'"
                @click="showPassword = !showPassword"
              >
                <Icon :name="showPassword ? 'eye-off' : 'eye'" :size="16" />
              </button>
            </div>
          </div>

          <div v-if="error" class="login-error">{{ error }}</div>

          <button class="btn btn-primary btn-block btn-lg" type="submit" :disabled="auth.loading">
            <span v-if="auth.loading" class="spinner"></span>
            {{ auth.loading ? 'Signing in…' : 'Sign in' }}
          </button>
        </form>

        <div class="login-hint">
          First launch uses <code>admin</code> / <code>admin123</code>. Change the password after
          signing in from Settings → Security.
        </div>
      </div>
    </section>
  </div>
</template>
