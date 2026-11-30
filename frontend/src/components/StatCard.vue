<script setup>
import Icon from './Icon.vue'

defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], default: 0 },
  icon: { type: String, default: 'chart' },
  tone: { type: String, default: '' },
  hint: { type: String, default: '' }
})
</script>

<template>
  <div class="stat-card">
    <div class="stat-top">
      <span class="stat-label">{{ label }}</span>
      <span class="stat-icon" :class="tone"><Icon :name="icon" :size="16" /></span>
    </div>
    <div class="stat-value">{{ value }}</div>
    <div v-if="hint || $slots.default" class="stat-foot">
      <slot>{{ hint }}</slot>
    </div>
  </div>
</template>
