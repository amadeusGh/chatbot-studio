import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './lib/api'
import { useAuthStore } from './stores/auth'
import { useSystemStore } from './stores/system'
import './assets/main.css'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)

setUnauthorizedHandler(() => {
  const auth = useAuthStore()
  const system = useSystemStore()
  auth.logout()
  system.reset()
  if (router.currentRoute.value.path !== '/login') {
    router.push({ path: '/login' })
  }
})

app.mount('#app')
