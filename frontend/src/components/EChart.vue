<template>
  <div ref="el" class="echart-box" :style="{ height }"></div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useThemeStore } from '../stores/theme'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '320px' },
})

const el = ref(null)
let chart = null
let observer, frame
const theme = useThemeStore()

function render() {
  if (!chart) return
  const dark = theme.isDark
  const base = {
    backgroundColor: 'transparent',
    textStyle: { color: dark ? '#c9d1d9' : '#303133' },
  }
  chart.setOption({ ...base, ...props.option }, true)
}

function resize() {
  chart && chart.resize()
}

onMounted(async () => {
  const echarts = await import('echarts')
  if (!el.value) return
  chart = echarts.init(el.value, null, { renderer: 'canvas' })
  render()
  observer = new ResizeObserver(() => {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(resize)
  })
  observer.observe(el.value)
})

watch(() => props.option, render, { deep: true })
watch(() => theme.isDark, render)

onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(frame)
  chart && chart.dispose()
  chart = null
})

defineExpose({ resize })
</script>

<style scoped>
.echart-box {
  width: 100%;
}
</style>
