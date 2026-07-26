<script setup>
import { computed } from 'vue'
import { number } from '../data/bench'

const props = defineProps({
  points: { type: Array, default: () => [] },
  labelKey: { type: String, required: true },
  valueKey: { type: String, required: true },
  valueLabel: { type: String, default: '' },
  secondaryKey: { type: String, default: '' },
  secondarySuffix: { type: String, default: '' },
  secondaryDigits: { type: Number, default: 2 },
  color: { type: String, default: '#16776f' },
  digits: { type: Number, default: 2 },
  suffix: { type: String, default: '' },
})

const max = computed(() => {
  const values = props.points.map((point) => Number(point[props.valueKey]) || 0)
  return Math.max(...values, 1)
})
</script>

<template>
  <div class="bar-chart" :aria-label="valueLabel">
    <div v-for="point in points" :key="point[labelKey]" class="bar-row">
      <div class="bar-row-label" :title="point[labelKey]">{{ point[labelKey] }}</div>
      <div class="bar-track">
        <div
          class="bar-fill"
          :style="{
            width: `${Math.max(1.5, (Number(point[valueKey]) / max) * 100)}%`,
            backgroundColor: color,
          }"
        ></div>
      </div>
      <div class="bar-value">
        <strong>{{ number(point[valueKey], digits) }}{{ suffix }}</strong>
        <small v-if="secondaryKey">
          {{ number(point[secondaryKey], secondaryDigits) }}{{ secondarySuffix }}
        </small>
      </div>
    </div>
  </div>
</template>
