<script setup>
import { computed } from 'vue'

const props = defineProps({
  name: { type: String, required: true },
  size: { type: Number, default: 20 },
})

const paths = {
  overview: ['M4 13h6V4H4v9Z', 'M14 20h6v-9h-6v9Z', 'M14 7h6V4h-6v3Z', 'M4 20h6v-3H4v3Z'],
  runs: ['M5 4h14v16H5z', 'M8 8h8', 'M8 12h8', 'M8 16h5'],
  compare: ['M4 18V8', 'M10 18V4', 'M16 18v-7', 'M22 18H2'],
  evidence: ['M6 3h9l3 3v15H6z', 'M14 3v4h4', 'M9 12h6', 'M9 16h6'],
  menu: ['M4 7h16', 'M4 12h16', 'M4 17h16'],
  search: ['m21 21-4.35-4.35', 'M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z'],
  arrow: ['M5 12h14', 'm13 6 6 6-6 6'],
  chevron: ['m9 18 6-6-6-6'],
  clock: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M12 7v5l3 2'],
  server: ['M4 5h16v6H4z', 'M4 13h16v6H4z', 'M8 8h.01', 'M8 16h.01'],
  filter: ['M4 5h16', 'M7 12h10', 'M10 19h4'],
  external: ['M14 4h6v6', 'M20 4 11 13', 'M18 13v7H4V6h7'],
  check: ['m5 12 4 4L19 6'],
  alert: ['M12 3 2.5 20h19L12 3Z', 'M12 9v4', 'M12 17h.01'],
  info: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M12 11v6', 'M12 7h.01'],
  close: ['M6 6l12 12', 'M18 6 6 18'],
}

const pathList = computed(() => paths[props.name] || paths.info)
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path v-for="path in pathList" :key="path" :d="path" />
  </svg>
</template>
