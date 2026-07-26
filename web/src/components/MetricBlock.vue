<script setup>
defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], default: '—' },
  unit: { type: String, default: '' },
  note: { type: String, default: '' },
  tone: { type: String, default: 'default' },
})
</script>

<template>
  <div class="metric-block" :class="`metric-${tone}`">
    <span class="metric-label">{{ label }}</span>
    <div class="metric-value">
      <strong>{{ value }}</strong>
      <small v-if="unit">{{ unit }}</small>
    </div>
    <p v-if="note">{{ note }}</p>
  </div>
</template>
