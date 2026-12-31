<template>
  <div class="page-container">
    <h2 class="page-title">日志查询</h2>

    <el-card shadow="never">
      <div class="toolbar">
        <el-select v-model="platform" placeholder="选择日志平台" style="width:180px"
                   @change="onPlatformChange">
          <el-option v-for="p in platforms" :key="p.provider"
                     :label="`${p.name}（${p.provider}）`" :value="p.provider" />
        </el-select>
        <el-select v-model="stream" placeholder="日志流" clearable style="width:140px"
                   @change="onStreamChange" v-loading="streamsLoading">
          <el-option v-for="s in streams" :key="s" :label="s" :value="s" />
        </el-select>
        <el-input v-model="keyword" placeholder="关键词（多词以空格分隔，OR 语义）" clearable
                  style="width:240px" @keyup.enter="query" />
        <el-select v-model="hosts" placeholder="主机名 / IP（可多选）" clearable filterable allow-create
                   multiple collapse-tags collapse-tags-tooltip default-first-option
                   style="width:210px" @change="query" v-loading="filtersLoading">
          <el-option v-for="h in hostOptions" :key="h" :label="hostLabel(h)" :value="h" />
        </el-select>
        <el-select v-model="levels" placeholder="级别（可多选）" clearable multiple
                   collapse-tags collapse-tags-tooltip style="width:200px" @change="query">
          <el-option v-for="l in LEVELS" :key="l" :label="l" :value="l" />
        </el-select>
        <el-select v-model="source" placeholder="来源" clearable filterable allow-create
                   default-first-option style="width:160px" @change="query"
                   v-loading="filtersLoading">
          <el-option v-for="s in sourceOptions" :key="s" :label="s" :value="s" />
        </el-select>
        <el-date-picker v-model="range" type="datetimerange" range-separator="至"
                        start-placeholder="开始" end-placeholder="结束"
                        :shortcuts="shortcuts" style="width:340px" />
        <el-button type="primary" :icon="Search" :loading="loading" @click="query">查询</el-button>
      </div>

      <el-table :data="logs" v-loading="loading" size="small" stripe height="560" border>
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ row.timestamp || fmtTime((row.ts || 0) * 1000) }}</template>
        </el-table-column>
        <el-table-column label="平台" width="96">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.platform || platform }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="级别" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="levelType(row.level)" effect="plain">{{ row.level || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="主机" width="150" show-overflow-tooltip><template #default="{row}"><router-link :to="{path:'/assets',query:hostIps[row.host]?{ip:hostIps[row.host]}:{keyword:row.host}}">{{row.host}}</router-link></template></el-table-column>
        <el-table-column prop="source" label="来源" width="130" show-overflow-tooltip />
        <el-table-column prop="message" label="日志内容" min-width="320" show-overflow-tooltip />
        <template #empty>
          <el-empty v-if="!platforms.length" description="尚未配置或启用日志平台，请先到「系统配置-日志平台」添加" />
          <el-empty v-else description="选择平台与时间范围后查询" />
        </template>
      </el-table>
      <div class="text-muted" v-if="logs.length" style="margin-top:8px">共 {{ logs.length }} 条（最多展示 500 条）</div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import {useRoute} from "vue-router"
const assetIp=String(useRoute().query.ip || "")
import { Search } from '@element-plus/icons-vue'
import api from '../../utils/api'
import { fmtTime } from '../../utils/format'

const platforms = ref([])
const platform = ref('')
const streams = ref([])
const stream = ref('')
const streamsLoading = ref(false)
const keyword = ref('')
const hosts = ref([])
const levels = ref([])
const source = ref('')
const range = ref(defaultRange())
const logs = ref([])
const loading = ref(false)
const hostOptions = ref([])
const hostIps = ref({})
const sourceOptions = ref([])
const filtersLoading = ref(false)

function hostLabel(h) {
  const ip = hostIps.value[h]
  return ip ? `${h}（${ip}）` : h
}

const LEVELS = ['严重', '错误', '警告', '信息', '调试', '追踪']

function defaultRange() {
  const end = new Date()
  const start = new Date(end.getTime() - 30 * 60 * 1000)
  return [start, end]
}

const shortcuts = [
  { text: '最近15分钟', value: () => { const e = new Date(); return [new Date(e - 15 * 60000), e] } },
  { text: '最近1小时', value: () => { const e = new Date(); return [new Date(e - 3600000), e] } },
  { text: '最近6小时', value: () => { const e = new Date(); return [new Date(e - 6 * 3600000), e] } },
  { text: '最近24小时', value: () => { const e = new Date(); return [new Date(e - 24 * 3600000), e] } },
]

function levelType(level) {
  const l = (level || '')
  if (['严重', '错误'].some((x) => l.includes(x))) return 'danger'
  if (['警告'].some((x) => l.includes(x))) return 'warning'
  if (['调试', '追踪'].some((x) => l.includes(x))) return 'info'
  return 'success'
}

async function loadPlatforms() {
  const { data } = await api.get('/logs/platforms')
  platforms.value = data
  if (data.length) {
    platform.value = data[0].provider
    await Promise.all([loadStreams(), loadFilters()])
    if(assetIp){
      hosts.value=hostOptions.value.filter(h=>h===assetIp || hostIps.value[h]===assetIp)
      if(!hosts.value.length) hosts.value=[assetIp]
      await query()
    }
  }
}

async function loadStreams() {
  if (!platform.value) return
  streamsLoading.value = true
  try {
    const { data } = await api.get('/logs/streams', { params: { platform: platform.value } })
    streams.value = data.streams || []
    // 默认选中第一个有数据的 stream（或留空用配置默认值）
    stream.value = ''
  } finally {
    streamsLoading.value = false
  }
}

async function loadFilters() {
  if (!platform.value) return
  filtersLoading.value = true
  try {
    const { data } = await api.get('/logs/filters', {
      params: { platform: platform.value, hours: 24, stream: stream.value || '' },
    })
    hostOptions.value = data.hosts || []
    hostIps.value = data.host_ips || {}
    sourceOptions.value = data.sources || []
  } finally {
    filtersLoading.value = false
  }
}

function onPlatformChange() {
  hosts.value = []
  source.value = ''
  stream.value = ''
  Promise.all([loadStreams(), loadFilters()])
  if (platform.value) query()
}

function onStreamChange() {
  hosts.value = []
  source.value = ''
  loadFilters()
  query()
}

async function query() {
  if (!platform.value) return
  loading.value = true
  try {
    const { data } = await api.get('/logs/query', {
      params: {
        platform: platform.value,
        keyword: keyword.value,
        hosts: hosts.value.join(','),
        levels: levels.value.join(','),
        source: source.value,
        stream: stream.value,
        start: range.value?.[0]?.toISOString(),
        end: range.value?.[1]?.toISOString(),
        limit: 500,
      },
    })
    logs.value = data.logs || []
  } finally {
    loading.value = false
  }
}

onMounted(loadPlatforms)
</script>
