<script setup>
import { useConfirmStore } from '../stores/confirm'
import Modal from './Modal.vue'

const confirm = useConfirmStore()
</script>

<template>
  <Modal
    :model-value="confirm.state.open"
    :title="confirm.state.title"
    size="sm"
    top
    @update:model-value="confirm.answer(false)"
  >
    <p class="text-2 pre-wrap">{{ confirm.state.message }}</p>
    <template #footer>
      <button type="button" class="btn btn-secondary" @click="confirm.answer(false)">
        {{ confirm.state.cancelLabel }}
      </button>
      <button
        type="button"
        class="btn"
        :class="confirm.state.tone === 'danger' ? 'btn-danger' : 'btn-primary'"
        @click="confirm.answer(true)"
      >
        {{ confirm.state.confirmLabel }}
      </button>
    </template>
  </Modal>
</template>
