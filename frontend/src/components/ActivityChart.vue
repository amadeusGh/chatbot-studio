<script setup>
import { computed } from 'vue'

const props = defineProps({
  series: { type: Array, default: () => [] },
  height: { type: Number, default: 190 },
  primaryKey: { type: String, default: 'inbound' },
  secondaryKey: { type: String, default: 'outbound' },
  primaryLabel: { type: String, default: 'incoming' },
  secondaryLabel: { type: String, default: 'outgoing' },
  primaryColor: { type: String, default: '#6366f1' },
  secondaryColor: { type: String, default: '#10b981' },
  formatValue: { type: Function, default: null },
  ariaLabel: { type: String, default: 'Messages over time' }
})

const WIDTH = 760
const PAD_X = 14
const PAD_TOP = 16
const PAD_BOTTOM = 28

const chartHeight = computed(() => props.height - PAD_TOP - PAD_BOTTOM)
const hasSecondary = computed(
  () =>
    Boolean(props.secondaryKey) &&
    props.series.some((day) => Number(day[props.secondaryKey] || 0) > 0)
)

const maxValue = computed(() => {
  const values = props.series.flatMap((day) => {
    const items = [Number(day[props.primaryKey] || 0)]
    if (hasSecondary.value) items.push(Number(day[props.secondaryKey] || 0))
    return items
  })
  const raw = Math.max(...values, 0)
  if (raw <= 0) return 4
  if (raw < 1) return Math.ceil(raw * 100) / 100
  return Math.max(4, Math.ceil(raw / 4) * 4)
})

const groupWidth = computed(() => (WIDTH - PAD_X * 2) / Math.max(props.series.length, 1))
const barWidth = computed(() => {
  const share = hasSecondary.value ? 0.28 : 0.42
  return Math.max(4, Math.min(16, groupWidth.value * share))
})

const bars = computed(() =>
  props.series.map((day, index) => {
    const center = PAD_X + groupWidth.value * index + groupWidth.value / 2
    const primary = Number(day[props.primaryKey] || 0)
    const secondary = hasSecondary.value ? Number(day[props.secondaryKey] || 0) : 0
    const primaryHeight = (primary / maxValue.value) * chartHeight.value
    const secondaryHeight = (secondary / maxValue.value) * chartHeight.value
    return {
      ...day,
      center,
      primary,
      secondary,
      primaryX: hasSecondary.value ? center - barWidth.value - 1 : center - barWidth.value / 2,
      secondaryX: center + 1,
      primaryY: PAD_TOP + chartHeight.value - primaryHeight,
      secondaryY: PAD_TOP + chartHeight.value - secondaryHeight,
      primaryH: primaryHeight,
      secondaryH: secondaryHeight
    }
  })
)

const labels = computed(() => {
  const step = props.series.length <= 7 ? 1 : 2
  const last = bars.value.length - 1
  return bars.value.filter((_, index) => {
    if (index === last) return true
    if (index % step !== 0) return false
    // Avoid a collision when the final label is one step after an even one.
    if (last % step !== 0 && index === last - 1) return false
    return true
  })
})

function displayValue(value) {
  return props.formatValue ? props.formatValue(value) : Math.round(value).toLocaleString()
}

const gridLines = computed(() =>
  [0, 0.5, 1].map((ratio) => ({
    y: PAD_TOP + chartHeight.value * ratio,
    value: maxValue.value * (1 - ratio)
  }))
)
</script>

<template>
  <svg
    class="chart-svg"
    :viewBox="`0 0 ${WIDTH} ${PAD_TOP + chartHeight + PAD_BOTTOM}`"
    role="img"
    :aria-label="ariaLabel"
  >
    <g>
      <line
        v-for="line in gridLines"
        :key="line.y"
        :x1="PAD_X"
        :x2="WIDTH - PAD_X"
        :y1="line.y"
        :y2="line.y"
        stroke="#eef0f4"
        stroke-width="1"
      />
      <text
        v-for="line in gridLines"
        :key="`label-${line.y}`"
        :x="PAD_X - 4"
        :y="line.y - 4"
        font-size="9"
        fill="#9aa3b2"
        text-anchor="end"
      >
        {{ displayValue(line.value) }}
      </text>
    </g>

    <g v-for="bar in bars" :key="bar.date">
      <rect
        :x="bar.primaryX"
        :y="bar.primaryY"
        :width="barWidth"
        :height="Math.max(bar.primaryH, bar.primary > 0 ? 2 : 0)"
        rx="3"
        :fill="primaryColor"
      >
        <title>{{ bar.label }} — {{ displayValue(bar.primary) }} {{ primaryLabel }}</title>
      </rect>
      <rect
        v-if="hasSecondary"
        :x="bar.secondaryX"
        :y="bar.secondaryY"
        :width="barWidth"
        :height="Math.max(bar.secondaryH, bar.secondary > 0 ? 2 : 0)"
        rx="3"
        :fill="secondaryColor"
      >
        <title>{{ bar.label }} — {{ displayValue(bar.secondary) }} {{ secondaryLabel }}</title>
      </rect>
    </g>

    <g>
      <text
        v-for="bar in labels"
        :key="`day-${bar.date}`"
        :x="bar.center"
        :y="PAD_TOP + chartHeight + 18"
        font-size="9.5"
        fill="#8a93a3"
        text-anchor="middle"
      >
        {{ bar.label }}
      </text>
    </g>
  </svg>
</template>
