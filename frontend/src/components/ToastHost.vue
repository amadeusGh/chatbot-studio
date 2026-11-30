<script setup>
import { useToastStore } from '../stores/toast'
import Icon from './Icon.vue'

const toast = useToastStore()

const icons = {
  success: 'check',
  error: 'alert-circle',
  info: 'info'
}
</script>

<template>
  <div class="toast-host">
    <div v-for="item in toast.items" :key="item.id" class="toast" :class="item.type">
      <Icon :name="icons[item.type] || 'info'" :size="15" />
      <span class="grow">{{ item.message }}</span>
      <button class="toast-close" type="button" aria-label="Dismiss" @click="toast.remove(item.id)">
        <Icon name="x" :size="12" />
      </button>
    </div>
  </div>
</template>
