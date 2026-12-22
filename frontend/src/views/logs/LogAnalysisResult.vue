<template>
  <div v-if="result" class="analysis-result">
    <el-row :gutter="12">
      <el-col v-for="card in result.cards || []" :key="card.label" :xs="12" :sm="8" :md="6" :lg="4">
        <el-card shadow="never" class="stat-card">
          <div class="stat-label">{{ card.label }}</div>
          <div class="stat-value" :class="`c-${card.color || 'primary'}`">{{ card.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col v-for="(section, index) in result.sections || []" :key="`${section.title}-${index}`"
              :xs="24" :md="section.span || 12">
        <el-card shadow="never" class="block-card">
          <template #header>{{ section.title }}</template>
          <template v-if="section.type === 'table'">
            <el-table :data="section.rows || []" size="small" stripe
                      :empty-text="section.empty || '暂无数据'">
              <el-table-column v-for="col in section.columns || []" :key="col.prop"
                               :prop="col.prop" :label="col.label"
                               :width="col.width" :min-width="col.minWidth"
                               :show-overflow-tooltip="col.showOverflowTooltip" />
            </el-table>
          </template>
          <template v-else>
            <div v-show="hasData(section)" :ref="(el) => setChartRef(el, index)"
                 class="chart" :class="{ 'chart-lg': (section.span || 12) >= 16 }" />
            <el-empty v-if="!hasData(section)" description="暂无数据" :image-size="70" />
          </template>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  result: { type: Object, default: null },
})

const chartEls = ref({})
const charts = {}

function setChartRef(el, index) {
  if (el) chartEls.value[index] = el
}

function hasData(section) {
  if (section.type === 'line') {
    return (section.series || []).some((s) => (s.data || []).some((v) => v > 0))
  }
  return (section.data || []).length > 0
}

function textColor() {
  const value = getComputedStyle(document.documentElement).getPropertyValue('--el-text-color-regular')
  return value.trim() || '#606266'
}

function axisColor() {
  return 'rgba(144, 147, 153, 0.35)'
}

function shortName(name, max = 34) {
  const text = String(name || '')
  return text.length > max ? `${text.slice(0, max)}…` : text
}

function buildOption(section) {
  const color = textColor()
  if (section.type === 'line') {
    return {
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { color } },
      grid: { left: 8, right: 24, top: 36, bottom: 8, containLabel: true },
      xAxis: {
        type: 'category', boundaryGap: false, data: section.x || [],
        axisLabel: { color }, axisLine: { lineStyle: { color: axisColor() } },
      },
      yAxis: {
        type: 'value', axisLabel: { color },
        splitLine: { lineStyle: { color: axisColor() } },
      },
      series: (section.series || []).map((s) => ({
        name: s.name, type: 'line', smooth: true, showSymbol: false,
        data: s.data, itemStyle: { color: s.color },
        areaStyle: s.area ? { opacity: 0.16 } : undefined,
      })),
    }
  }
  if (section.type === 'pie') {
    return {
      color: ['#409EFF', '#67C23A', '#E6A23C', '#F56C6C', '#909399', '#9B7FF0', '#36CFC9', '#FF9F7F'],
      tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
      legend: { bottom: 0, type: 'scroll', textStyle: { color } },
      series: [{
        type: 'pie', radius: ['42%', '66%'], center: ['50%', '44%'],
        avoidLabelOverlap: true, itemStyle: { borderWidth: 2, borderColor: 'transparent' },
        label: { color, formatter: '{b}\n{c}' },
        data: section.data || [],
      }],
    }
  }
  const items = section.horizontal ? [...(section.data || [])].reverse() : (section.data || [])
  const categoryAxis = {
    type: 'category',
    data: items.map((i) => shortName(i.name)),
    axisLabel: { color },
    axisLine: { lineStyle: { color: axisColor() } },
    inverse: false,
  }
  const valueAxis = {
    type: 'value', axisLabel: { color },
    splitLine: { lineStyle: { color: axisColor() } },
  }
  return {
    color: [section.color || '#409EFF'],
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 8, right: 32, top: 16, bottom: 8, containLabel: true },
    xAxis: section.horizontal ? valueAxis : categoryAxis,
    yAxis: section.horizontal ? categoryAxis : valueAxis,
    series: [{
      name: section.series_name || '数量', type: 'bar',
      data: items.map((i) => i.value), barMaxWidth: 18,
      itemStyle: { color: section.color || '#409EFF', borderRadius: section.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0] },
    }],
  }
}

function renderAll() {
  const data = props.result
  if (!data) return
  nextTick(() => {
    (data.sections || []).forEach((section, index) => {
      if (section.type === 'table' || !hasData(section)) return
      const el = chartEls.value[index]
      if (!el) return
      if (!charts[index]) charts[index] = echarts.init(el)
      charts[index].setOption(buildOption(section), true)
      charts[index].resize()
    })
  })
}

function resizeAll() {
  Object.values(charts).forEach((chart) => chart.resize())
}

watch(() => props.result, () => {
  Object.keys(charts).forEach((key) => {
    charts[key].dispose()
    delete charts[key]
  })
  chartEls.value = {}
  renderAll()
}, { deep: false })

window.addEventListener('resize', resizeAll)

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeAll)
  Object.values(charts).forEach((chart) => chart.dispose())
})
</script>

<style scoped>
.stat-card {
  margin-bottom: 12px;
}

.stat-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}

.stat-value {
  font-size: 22px;
  font-weight: 600;
  line-height: 1.25;
  word-break: break-all;
}

.c-primary { color: var(--el-color-primary); }
.c-danger { color: var(--el-color-danger); }
.c-warning { color: var(--el-color-warning); }
.c-success { color: var(--el-color-success); }
.c-info { color: var(--el-text-color-regular); }

.block-card {
  margin-bottom: 12px;
}

.block-card :deep(.el-card__header) {
  padding: 12px 16px;
  font-weight: 600;
}

.chart {
  width: 100%;
  height: 300px;
}

.chart-lg {
  height: 320px;
}

@media (max-width: 768px) {
  .chart,
  .chart-lg {
    height: 260px;
  }

  .stat-value {
    font-size: 18px;
  }
}
</style>
