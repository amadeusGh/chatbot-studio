<script setup>
import { computed } from 'vue'

const props = defineProps({
  series: { type: Array, default: () => [] },
  height: { type: Number, default: 190 }
})

const WIDTH = 760
const PAD_X = 14
const PAD_TOP = 16
const PAD_BOTTOM = 28

const chartHeight = computed(() => props.height - PAD_TOP - PAD_BOTTOM)
const maxValue = computed(() => {
  const values = props.series.flatMap((day) => [day.inbound || 0, day.outbound || 0])
  const max = Math.max(...values, 1)
  return Math.max(4, Math.ceil(max / 4) * 4)
})

const groupWidth = computed(() => (WIDTH - PAD_X * 2) / Math.max(props.series.length, 1))
const barWidth = computed(() => Math.max(4, Math.min(14, groupWidth.value * 0.28)))

const bars = computed(() =>
  props.series.map((day, index) => {
    const center = PAD_X + groupWidth.value * index + groupWidth.value / 2
    const inboundHeight = ((day.inbound || 0) / maxValue.value) * chartHeight.value
    const outboundHeight = ((day.outbound || 0) / maxValue.value) * chartHeight.value
    return {
      ...day,
      center,
      inbound: day.inbound || 0,
      outbound: day.outbound || 0,
      inboundX: center - barWidth.value - 1,
      outboundX: center + 1,
      inboundY: PAD_TOP + chartHeight.value - inboundHeight,
      outboundY: PAD_TOP + chartHeight.value - outboundHeight,
      inboundH: inboundHeight,
      outboundH: outboundHeight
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

const gridLines = computed(() =>
  [0, 0.5, 1].map((ratio) => ({
    y: PAD_TOP + chartHeight.value * ratio,
    value: Math.round(maxValue.value * (1 - ratio))
  }))
)
</script>

<template>
  <svg
    class="chart-svg"
    :viewBox="`0 0 ${WIDTH} ${PAD_TOP + chartHeight + PAD_BOTTOM}`"
    role="img"
    aria-label="Messages over time"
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
        {{ line.value }}
      </text>
    </g>

    <g v-for="bar in bars" :key="bar.date">
      <rect
        :x="bar.inboundX"
        :y="bar.inboundY"
        :width="barWidth"
        :height="Math.max(bar.inboundH, bar.inbound > 0 ? 2 : 0)"
        rx="3"
        fill="#6366f1"
      >
        <title>{{ bar.label }} — {{ bar.inbound }} incoming</title>
      </rect>
      <rect
        :x="bar.outboundX"
        :y="bar.outboundY"
        :width="barWidth"
        :height="Math.max(bar.outboundH, bar.outbound > 0 ? 2 : 0)"
        rx="3"
        fill="#10b981"
      >
        <title>{{ bar.label }} — {{ bar.outbound }} outgoing</title>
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
