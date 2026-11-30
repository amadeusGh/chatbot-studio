<script setup>
import { ref } from 'vue'
import Icon from './Icon.vue'
import { useToastStore } from '../stores/toast'

const props = defineProps({
  value: { type: String, default: '' },
  label: { type: String, default: '' }
})

const toast = useToastStore()
const copied = ref(false)

async function copy() {
  if (!props.value) return
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(props.value)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = props.value
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      document.execCommand('copy')
      document.body.removeChild(textarea)
    }
    copied.value = true
    window.setTimeout(() => (copied.value = false), 1600)
    toast.success('Copied to clipboard')
  } catch {
    toast.error('Could not copy to clipboard')
  }
}
</script>

<template>
  <div class="copy-field" :title="value">
    <span v-if="label" class="tiny muted nowrap">{{ label }}</span>
    <span class="value">{{ value || '—' }}</span>
    <button type="button" :aria-label="`Copy ${label || 'value'}`" @click="copy">
      <Icon :name="copied ? 'check' : 'copy'" :size="13" />
    </button>
  </div>
</template>
