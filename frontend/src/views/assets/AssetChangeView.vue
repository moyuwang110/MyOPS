<template>
  <div class="page-container">
    <h2 class="page-title">变更记录</h2>

    <el-card shadow="never">
      <div class="toolbar">
        <el-input v-model="keyword" placeholder="对象名 / 字段 / 说明" clearable
                  style="width: 240px" :prefix-icon="Search" @keyup.enter="query" />
        <el-select v-model="category" placeholder="对象类别" clearable style="width:140px" @change="query">
          <el-option v-for="kind in categories" :key="kind" :label="kind" :value="kind" />
        </el-select>
        <el-select v-model="actionFilter" placeholder="动作" clearable style="width: 130px" @change="query">
          <el-option v-for="(label, key) in actionLabels" :key="key" :label="label" :value="key" />
        </el-select>
        <el-input v-model="operatorFilter" placeholder="操作人" clearable
                  style="width: 160px" @keyup.enter="query" />
        <el-button type="primary" :icon="Search" :loading="loading" @click="query">查询</el-button>
        <span class="flex-grow" />
        <span class="text-muted">共 {{ total }} 条记录</span>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>

      <el-table :data="items" v-loading="loading" stripe border style="width: 100%; margin-top: 14px">
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="ci_name" label="变更对象" min-width="160" show-overflow-tooltip />
        <el-table-column prop="ci_type" label="类型" width="110" align="center">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ typeLabel(row.ci_type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="动作" width="110" align="center">
          <template #default="{ row }">
            <el-tag :type="actionTag(row.action)" size="small">{{ actionLabels[row.action] || row.action }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="变更内容" min-width="280">
          <template #default="{ row }">
            <el-button link type="primary" @click="current=row; opened=true">查看详情</el-button>
            <span class="summary">{{ row.detail || row.field || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="operator" label="操作人" width="140" show-overflow-tooltip />
        <template #empty>
          <el-empty description="暂无变更记录" />
        </template>
      </el-table>

      <el-pagination class="pager" background layout="total, sizes, prev, pager, next"
                     :total="total" v-model:current-page="page" v-model:page-size="pageSize"
                     :page-sizes="[20, 50, 100, 200]" @current-change="load" @size-change="load" />
    </el-card>
    <el-drawer v-model="opened" title="变更详情" size="min(800px,96vw)">
      <template v-if="current">
        <h3>{{ current.ci_name }} · {{ actionLabels[current.action] || current.action }}</h3>
        <p>{{ current.operator }} · {{ fmtTime(current.created_at) }}</p>
        <p>{{ current.detail }}</p>
        <el-table :data="diffRows(current)" border empty-text="无可展示的字段差异">
          <el-table-column prop="field" label="字段" min-width="120" />
          <el-table-column label="变更前" min-width="160">
            <template #default="{row}"><span class="old">{{ row.before }}</span></template>
          </el-table-column>
          <el-table-column label="变更后" min-width="160">
            <template #default="{row}"><span class="new">{{ row.after }}</span></template>
          </el-table-column>
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import api from '../../utils/api'
import { fmtTime } from '../../utils/format'

import { diffRows } from './changeDiff.js'

const categories = ['资产','模型','属性','资产授权','模型分组','模型归属','关系类型','资产关系','机柜','设备上架','监控映射']
const category = ref('')
const current = ref(null)
const opened = ref(false)
function query() {
  page.value = 1
  load()
}

const actionLabels = {
  create: '新建', update: '更新', delete: '删除',
  restore: '恢复', sync: '同步', import: '导入',
}

const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const keyword = ref('')
const actionFilter = ref('')
const operatorFilter = ref('')
const loading = ref(false)

function actionTag(a) {
  return { create: 'success', update: 'primary', delete: 'danger',
    restore: 'warning', sync: 'info', import: 'info' }[a] || 'info'
}
function typeLabel(t) {
  return { server: '服务器', vm: '虚拟机', database: '数据库',
    middleware: '中间件', network_device: '网络设备', app: '应用系统' }[t] || t || '-'
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/assets/changes', {
      params: {
        category: category.value || undefined,
        keyword: keyword.value.trim() || undefined,
        action: actionFilter.value || undefined,
        operator: operatorFilter.value.trim() || undefined,
        page: page.value,
        page_size: pageSize.value,
      },
    })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '获取变更记录失败')
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.summary { margin-left: 10px; overflow-wrap: anywhere }
.old,.new { white-space:pre-wrap; overflow-wrap:anywhere }
.old {
  color: var(--el-color-danger);
  text-decoration: line-through;
}
.new {
  color: var(--el-color-success);
  font-weight: 600;
}
.arrow {
  color: var(--el-text-color-secondary);
}
</style>
