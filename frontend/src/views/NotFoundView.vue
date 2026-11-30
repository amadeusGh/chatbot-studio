<script setup>
import { RouterLink } from 'vue-router'
import Icon from '../components/Icon.vue'
</script>

<template>
  <div class="page" style="display: flex; align-items: center; justify-content: center; min-height: 80vh">
    <div class="card" style="max-width: 460px; width: 100%">
      <div class="empty" style="padding: 46px 28px">
        <div class="empty-icon" style="width: 58px; height: 58px; border-radius: 16px">
          <Icon name="search" :size="26" />
        </div>
        <h4 style="font-size: 20px">Page not found</h4>
        <p>The page you are looking for does not exist or has moved.</p>
        <div class="flex gap-8 mt-16">
          <RouterLink to="/" class="btn btn-primary">
            <Icon name="dashboard" :size="15" />
            Go to overview
          </RouterLink>
          <RouterLink to="/bots" class="btn btn-secondary">
            <Icon name="bot" :size="15" />
            View bots
          </RouterLink>
        </div>
      </div>
    </div>
  </div>
</template>
