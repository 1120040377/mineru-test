<script setup>
defineProps({
  tone: { type: String, default: 'neutral' },
  label: { type: String, required: true },
})
</script>

<template>
  <span class="status-pill" :class="`is-${tone}`">
    <i></i>
    {{ label }}
  </span>
</template>
