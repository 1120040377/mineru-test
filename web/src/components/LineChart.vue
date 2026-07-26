<script setup>
import { computed, ref } from 'vue'
import { number, secondsPerPage } from '../data/bench'

const props = defineProps({
  points: { type: Array, default: () => [] },
  xKey: { type: String, required: true },
  series: { type: Array, default: () => [] },
  height: { type: Number, default: 292 },
  ariaLabel: { type: String, default: '折线图' },
})

const width = 760
const margin = { top: 20, right: 58, bottom: 42, left: 54 }
const plotWidth = width - margin.left - margin.right
const hovered = ref(null)

function axisRange(axis) {
  const keys = props.series.filter((item) => (item.axis || 'left') === axis).map((item) => item.key)
  const values = props.points.flatMap((point) =>
    keys.map((key) => Number(point[key])).filter((value) => Number.isFinite(value)),
  )
  if (!values.length) return { min: 0, max: 1 }
  let min = Math.min(...values)
  let max = Math.max(...values)
  const spread = max - min
  const padding = spread ? spread * 0.14 : Math.max(Math.abs(max) * 0.1, 1)
  min = Math.max(0, min - padding)
  max += padding
  return { min, max }
}

const leftRange = computed(() => axisRange('left'))
const rightRange = computed(() => axisRange('right'))
const plotHeight = computed(() => props.height - margin.top - margin.bottom)

function xAt(index) {
  if (props.points.length < 2) return margin.left + plotWidth / 2
  return margin.left + (index / (props.points.length - 1)) * plotWidth
}

function yAt(value, axis = 'left') {
  const range = axis === 'right' ? rightRange.value : leftRange.value
  const ratio = (Number(value) - range.min) / (range.max - range.min || 1)
  return margin.top + plotHeight.value - ratio * plotHeight.value
}

function linePath(item) {
  const segments = []
  let active = false
  props.points.forEach((point, index) => {
    const value = Number(point[item.key])
    if (!Number.isFinite(value)) {
      active = false
      return
    }
    segments.push(`${active ? 'L' : 'M'} ${xAt(index).toFixed(2)} ${yAt(value, item.axis).toFixed(2)}`)
    active = true
  })
  return segments.join(' ')
}

function tickValues(range) {
  return Array.from({ length: 5 }, (_, index) => range.min + ((range.max - range.min) * index) / 4)
}

function formatTick(value) {
  if (Math.abs(value) >= 100) return number(value, 0)
  if (Math.abs(value) >= 10) return number(value, 1)
  return number(value, 3)
}

function displayValue(value, item) {
  if (!Number.isFinite(Number(value))) return '—'
  if (item.format === 'throughput') {
    return `${number(value, item.digits ?? 4)} pages/s · ${secondsPerPage(value)} s/page`
  }
  if (item.format === 'percent') return `${number(value, 1)}%`
  if (item.format === 'seconds') return `${number(value, 2)} s`
  if (item.format === 'money') return `¥${number(value, 2)}`
  return number(value, item.digits ?? 3)
}

function onMove(event) {
  if (!props.points.length) return
  const bounds = event.currentTarget.getBoundingClientRect()
  const svgX = ((event.clientX - bounds.left) / bounds.width) * width
  const relative = Math.min(1, Math.max(0, (svgX - margin.left) / plotWidth))
  hovered.value = Math.round(relative * (props.points.length - 1))
}

const labelIndexes = computed(() => {
  if (props.points.length <= 5) return props.points.map((_, index) => index)
  return [...new Set([0, Math.round((props.points.length - 1) / 3), Math.round(((props.points.length - 1) * 2) / 3), props.points.length - 1])]
})
</script>

<template>
  <div class="line-chart">
    <svg
      :viewBox="`0 0 ${width} ${height}`"
      role="img"
      :aria-label="ariaLabel"
      @mousemove="onMove"
      @mouseleave="hovered = null"
    >
      <g class="chart-grid">
        <line
          v-for="tick in tickValues(leftRange)"
          :key="tick"
          :x1="margin.left"
          :x2="width - margin.right"
          :y1="yAt(tick)"
          :y2="yAt(tick)"
        />
      </g>

      <g class="chart-axis-labels chart-axis-left">
        <text
          v-for="tick in tickValues(leftRange)"
          :key="tick"
          :x="margin.left - 10"
          :y="yAt(tick) + 4"
          text-anchor="end"
        >
          {{ formatTick(tick) }}
        </text>
      </g>

      <g v-if="series.some((item) => item.axis === 'right')" class="chart-axis-labels chart-axis-right">
        <text
          v-for="tick in tickValues(rightRange)"
          :key="tick"
          :x="width - margin.right + 10"
          :y="yAt(tick, 'right') + 4"
        >
          {{ formatTick(tick) }}
        </text>
      </g>

      <g class="chart-x-labels">
        <text
          v-for="index in labelIndexes"
          :key="index"
          :x="xAt(index)"
          :y="height - 12"
          text-anchor="middle"
        >
          {{ points[index]?.[xKey] }}
        </text>
      </g>

      <path
        v-for="item in series"
        :key="item.key"
        class="chart-line"
        :d="linePath(item)"
        :stroke="item.color"
      />

      <g v-if="hovered !== null && points[hovered]" class="chart-hover">
        <line
          :x1="xAt(hovered)"
          :x2="xAt(hovered)"
          :y1="margin.top"
          :y2="height - margin.bottom"
        />
        <circle
          v-for="item in series"
          :key="item.key"
          :cx="xAt(hovered)"
          :cy="yAt(points[hovered][item.key], item.axis)"
          r="4"
          :fill="item.color"
        />
      </g>
    </svg>

    <div class="chart-legend">
      <span v-for="item in series" :key="item.key">
        <i :style="{ backgroundColor: item.color }"></i>{{ item.label }}
      </span>
    </div>

    <div v-if="hovered !== null && points[hovered]" class="chart-tooltip">
      <strong>{{ xKey }} {{ points[hovered][xKey] }}</strong>
      <span v-for="item in series" :key="item.key">
        <i :style="{ backgroundColor: item.color }"></i>
        {{ item.label }} <b>{{ displayValue(points[hovered][item.key], item) }}</b>
      </span>
    </div>
  </div>
</template>
