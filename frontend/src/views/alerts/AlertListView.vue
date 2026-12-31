<template>
  <div class="page-container">
    <h2 class="page-title">告警管理</h2>
    <el-tag v-if="route.query.ip" closable @close="router.push({name:route.name})">资产 IP · {{route.query.ip}}</el-tag>
    <el-tabs :model-value="route.name" @tab-change="name => router.push({ name, query:route.query })">
      <el-tab-pane label="未恢复" name="alerts" />
      <el-tab-pane label="已恢复" name="alerts-resolved" />
    </el-tabs>
    <AlertTable :host-ip="String(route.query.ip || '')" v-if="route.name === 'alerts-resolved'" :key="'resolved'+route.fullPath"
                status="resolved" show-recovered-at empty-text="暂无已恢复告警" />
    <AlertTable :host-ip="String(route.query.ip || '')" v-else :key="'problem'+route.fullPath" status="problem" show-noise show-acknowledge
                empty-text="暂无未恢复告警" />
  </div>
</template>

<script setup>
import { useRoute, useRouter } from 'vue-router'
import AlertTable from '../../components/AlertTable.vue'

const route = useRoute()
const router = useRouter()
</script>
