<template>
  <el-button @click="open">模型映射</el-button>
  <el-drawer v-model="visible" title="模型映射与监控关联" size="min(980px,96vw)" append-to-body>
    <el-tabs v-model="tab">
      <el-tab-pane label="来源与字段" name="models">
        <el-input v-model="term" clearable placeholder="查找原模型、目标编码或名称"/>
        <el-table :data="catalog" height="65vh" stripe>
          <el-table-column prop="origin" label="VEOPS 编码" min-width="150"/>
          <el-table-column prop="name" label="MYOPS 模型" min-width="140"/>
          <el-table-column prop="code" label="目标编码" min-width="160"/>
          <el-table-column prop="identity_attr" label="唯一标识" min-width="135"/>
          <el-table-column prop="ip_field" label="关联 IP" min-width="120"/>
          <el-table-column label="监控匹配" min-width="140">
            <template #default="{row}">{{row.role==='vm'?'Zabbix / vCenter':row.role==='server'?'Zabbix':'—'}}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane v-if="canEdit" label="监控关联" name="hosts">
        <p>同步只匹配现有主机。未命中或匹配冲突时请人工确认，vCenter 仅关联虚拟机。</p>
        <el-switch v-model="pending" active-text="仅待确认"/>
        <el-button link @click="load">刷新</el-button>
        <el-table :data="rows" height="60vh" empty-text="暂无记录，请在导入资产后同步">
          <el-table-column prop="source" label="来源" width="90"/>
          <el-table-column prop="name" label="监控对象"/>
          <el-table-column prop="ip" label="IP"/>
          <el-table-column prop="reason" label="匹配状态"/>
          <el-table-column label="关联资产" min-width="230">
            <template #default="{row}">
              <el-select v-model="draft[row.id]" clearable filterable placeholder="选择已有资产">
                <el-option v-for="h in (row.source==='vcenter'?vms:hosts)" :key="h.id" :value="h.id" :label="[h.model,h.name,h.ip,'#'+h.id].join(' · ')"/>
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="90">
            <template #default="{row}"><el-button link type="primary" :disabled="!draft[row.id]&&!row.ci_id" @click="save(row)">{{draft[row.id]?'确认':'解除'}}</el-button></template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </el-drawer>
</template>
<script setup>
import {computed,ref} from 'vue'
import {ElMessage} from 'element-plus'
import api from '../../utils/api'
import {useAuthStore} from '../../stores/auth'
const props=defineProps({types:Array})
const auth=useAuthStore()
const canEdit=computed(()=>!auth.limited&&auth.has('asset.edit'))
const visible=ref(false),tab=ref('models'),term=ref(''),pending=ref(true)
const items=ref([]),hosts=ref([]),draft=ref({})
const vms=computed(()=>hosts.value.filter(h=>h.role==='vm'))
const rows=computed(()=>items.value.filter(r=>!pending.value||!r.ci_id))
const catalog=computed(()=>props.types.filter(t=>t.origin&&[t.name,t.code,t.origin].join(' ').toLowerCase().includes(term.value.trim().toLowerCase())))
function open(){
  visible.value=true
  if(canEdit.value) load()
}
async function load(){
  try{
    const {data}=await api.get('/assets/monitor-bindings')
    items.value=data.items
    hosts.value=data.hosts
    draft.value=Object.fromEntries(data.items.map(r=>[r.id,r.ci_id]))
  }catch{ElMessage.error('读取监控关联失败')}
}
async function save(row){
  try{
    const id=draft.value[row.id]||null
    await api.put('/assets/monitor-bindings/'+row.id,{ci_id:id})
    row.ci_id=id
    row.reason=id?'人工确认':'待重新匹配'
    ElMessage.success('已保存')
  }catch{ElMessage.error('保存失败，请刷新资产后重试')}
}
</script>
