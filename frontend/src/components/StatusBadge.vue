<script setup>
import { computed } from 'vue'
import { statusMeta } from '../lib/format'

const props = defineProps({
  status: { type: String, default: '' },
  label: { type: String, default: '' }
})

const meta = computed(() => statusMeta(props.status))
</script>

<template>
  <span class="badge" :class="`badge--${meta.tone}`">
    <span class="dot" :class="{ 'status-pulse': meta.pulse }"></span>
    {{ label || meta.label }}
  </span>
</template>
