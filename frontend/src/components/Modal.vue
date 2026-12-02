<script setup>
import { onBeforeUnmount, watch } from 'vue'
import Icon from './Icon.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  size: { type: String, default: '' },
  closable: { type: Boolean, default: true },
  top: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue'])

function close() {
  emit('update:modelValue', false)
}

function onKeydown(event) {
  if (event.key === 'Escape' && props.modelValue && props.closable) close()
}

let previousOverflow = ''

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      window.addEventListener('keydown', onKeydown)
    } else {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', onKeydown)
    }
  }
)

onBeforeUnmount(() => {
  document.body.style.overflow = previousOverflow
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="fade">
      <div v-if="modelValue" class="modal-backdrop" :class="{ 'modal-backdrop--top': top }" @click.self="closable && close()">
        <div
          class="modal"
          :class="{
            'modal--lg': size === 'lg',
            'modal--xl': size === 'xl',
            'modal--sm': size === 'sm'
          }"
          role="dialog"
          aria-modal="true"
        >
          <div class="modal-header">
            <div class="grow">
              <h3>{{ title }}</h3>
              <div v-if="subtitle" class="sub">{{ subtitle }}</div>
            </div>
            <button
              v-if="closable"
              type="button"
              class="modal-close"
              aria-label="Close"
              @click="close"
            >
              <Icon name="x" :size="16" />
            </button>
          </div>
          <div class="modal-body">
            <slot />
          </div>
          <div v-if="$slots.footer" class="modal-footer">
            <slot name="footer" />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
