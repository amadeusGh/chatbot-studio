<script setup>
import { computed } from 'vue'
import { avatarStyle, initials } from '../lib/format'

const props = defineProps({
  name: { type: String, default: '' },
  size: { type: String, default: 'md' }
})

const style = computed(() => avatarStyle(props.name))
const letters = computed(() => initials(props.name))
</script>

<template>
  <span
    class="avatar"
    :class="{ 'avatar--sm': size === 'sm', 'avatar--lg': size === 'lg' }"
    :style="style"
  >
    {{ letters }}
  </span>
</template>
