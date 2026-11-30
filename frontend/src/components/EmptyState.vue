<script setup>
import Icon from './Icon.vue'

defineProps({
  icon: { type: String, default: 'inbox' },
  title: { type: String, default: 'Nothing here yet' },
  text: { type: String, default: '' }
})
</script>

<template>
  <div class="empty">
    <div class="empty-icon"><Icon :name="icon" :size="22" /></div>
    <h4>{{ title }}</h4>
    <p v-if="text">{{ text }}</p>
    <div v-if="$slots.default" class="mt-8"><slot /></div>
  </div>
</template>
