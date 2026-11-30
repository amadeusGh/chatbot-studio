<script setup>
import { ref } from 'vue'
import Icon from './Icon.vue'
import { formatDate, relativeTime } from '../lib/format'

const props = defineProps({
  items: { type: Array, default: () => [] },
  showBot: { type: Boolean, default: true }
})

const expanded = ref(new Set())

function toggle(id) {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

function levelIcon(level) {
  return level === 'error' ? 'alert-circle' : level === 'warning' ? 'alert-triangle' : 'info'
}

function hasDetails(details) {
  return details && Object.keys(details).length > 0
}
</script>

<template>
  <div class="log-list">
    <div v-for="event in items" :key="event.id" class="log-row">
      <span class="log-level" :class="event.level">
        <Icon :name="levelIcon(event.level)" :size="13" />
      </span>
      <div class="log-main">
        <div class="flex gap-6 wrap">
          <span class="log-action">{{ event.action }}</span>
          <span v-if="showBot && event.bot_name" class="tiny muted">{{ event.bot_name }}</span>
          <span class="tiny muted">{{ event.actor_type }}<template v-if="event.actor_id"> · {{ event.actor_id }}</template></span>
        </div>
        <div class="log-msg">{{ event.message }}</div>
        <button
          v-if="hasDetails(event.details)"
          type="button"
          class="btn-link tiny mt-4"
          @click="toggle(event.id)"
        >
          {{ expanded.has(event.id) ? 'Hide details' : 'Show details' }}
        </button>
        <div v-if="expanded.has(event.id)" class="log-details">
          {{ JSON.stringify(event.details, null, 2) }}
        </div>
      </div>
      <div class="log-meta">
        <div>{{ relativeTime(event.created_at) }}</div>
        <div class="tiny" style="margin-top: 2px">{{ formatDate(event.created_at) }}</div>
      </div>
    </div>
  </div>
</template>
