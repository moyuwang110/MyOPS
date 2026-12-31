<template>
  <el-drawer :model-value="true" :title="'权限设置 · '+(user.display_name||user.username)"
    size="min(740px,100vw)" :close-on-click-modal="false" :before-close="cancel">
    <el-alert v-if="failed" type="error" title="授权读取失败，请关闭后重试" :closable="false"/>
    <div v-else-if="!data" v-loading="true" style="height:180px"/>
    <template v-else>
      <div class="bar">
        <el-tag>{{user.role_name||user.role}}</el-tag>
        <span>{{user.username}}</span>
        <el-select v-model="source" filterable remote :remote-method="search" @visible-change="v=>v&&search('')"
          style="width:210px;margin-left:auto" placeholder="搜索要复制的用户">
          <el-option v-for="u in candidates" :key="u.id" :value="u.id" :label="(u.display_name||u.username)+' · '+u.username"/>
        </el-select>
        <el-button :disabled="!source||saving" @click="copy">复制权限</el-button>
      </div>
      <el-tabs v-model="tab">
        <el-tab-pane label="菜单权限" name="menu">
          <p>始终保留资产中心、日志中心和运维知识库。{{limited?'监控、分析报告和报表仅展示授权主机。安全情报独立授权。':'首页及告警操作沿用角色权限。'}}</p>
          <section v-for="group in groups" :key="group.name">
            <el-checkbox :model-value="all(group)" :indeterminate="some(group)&&!all(group)"
              :disabled="!available(group).length" @change="v=>available(group).forEach(i=>i.checked=v)">
              <b>{{group.name}}</b>
            </el-checkbox>
            <div v-for="i in group.items" :key="i.key" class="line">
              <el-checkbox :disabled="!!reason(i)" :model-value="!reason(i)&&i.checked" @change="v=>i.checked=v">{{i.label.split(' · ').pop()}}</el-checkbox>
              <small>{{reason(i)||(i.key==='intel'?'含晨检摘要':'')}}</small>
            </div>
          </section>
          <el-button link type="primary" @click="data.items.forEach(i=>{if(!reason(i))i.checked=i.default})">恢复菜单默认值</el-button>
        </el-tab-pane>
        <el-tab-pane label="资产权限" name="assets">
          <AssetAccess :types="types" :meta="meta" :grants="grants" :can-write="can('asset.edit')"/>
        </el-tab-pane>
        <el-tab-pane label="监控资源" name="resources">
          <el-radio-group v-model="limited" @change="switchMode">
            <el-radio-button :value="false">沿用角色全局范围</el-radio-button>
            <el-radio-button :value="true">限定主机范围</el-radio-button>
          </el-radio-group>
          <p v-if="!limited">使用角色原有可见范围。切换至限定模式后可按主机组、单台主机或全部服务器授权。</p>
          <template v-else>
            <p>各范围取并集，留空将看不到任何主机告警。可在菜单权限中单独开启受限视图，仅显示授权主机。</p>
            <el-button @click="suggest">从 Zabbix 导入建议</el-button>
            <el-select v-if="suggestions.length" placeholder="选择动作填入草稿" :model-value="null" @change="i=>applyRules(suggestions[i].rules)">
              <el-option v-for="(s,i) in suggestions" :key="i" :value="i" :label="s.name"/>
            </el-select>
            <p v-if="!inventory">主机清单不可用或加载中 <el-button link @click="loadHosts">重试</el-button></p>
            <el-form label-position="top">
              <el-checkbox v-model="r.servers">全部服务器（Windows / Linux Agent 模板）</el-checkbox>
              <el-form-item label="主机组"><el-select multiple filterable clearable v-model="r.groups" :disabled="!inventory"><el-option v-for="g in inventory?.groups" :key="g.groupid" :label="g.name" :value="g.groupid"/></el-select></el-form-item>
              <el-form-item label="额外主机"><el-select multiple filterable clearable v-model="r.hosts" :disabled="!inventory"><el-option v-for="h in inventory?.hosts" :key="h.id" :label="h.name" :value="h.id"/></el-select></el-form-item>
              <el-checkbox v-model="r.ack" :disabled="!can('alert.acknowledge')">确认告警</el-checkbox>
              <el-checkbox v-model="r.close" :disabled="!can('alert.close')">关闭告警</el-checkbox>
              <el-checkbox v-model="r.apm" :disabled="!can('log.view')">我的告警内 APM 摘要</el-checkbox>
            </el-form>
          </template>
        </el-tab-pane>
        <el-tab-pane label="告警通知" name="notify">
          <p v-if="!limited">站内提醒用于「我的告警」，请先在监控资源中限定主机范围。全局告警发送策略不受影响。</p>
          <template v-else>
            <el-checkbox v-model="r.notify">工作台站内提醒</el-checkbox>
            <el-select v-model="r.severity" :disabled="!r.notify"><el-option v-for="(s,i) in levels" :key="i" :label="s+'及以上'" :value="i"/></el-select>
            <p>仅提醒授权范围内的未确认告警。不会修改 Zabbix 发送动作。</p>
          </template>
        </el-tab-pane>
        <el-tab-pane label="权限预览" name="preview">
          <h4>可选菜单</h4>{{selected.map(i=>i.label).join('、')||'未选择'}}
          <h4>公共入口</h4>资产中心、日志中心、运维知识库
          <h4>资产模型</h4>
          <el-tag v-for="t in types.filter(t=>grants[t.id])" :key="t.id">{{t.name}} · {{grants[t.id]==='write'?'读写':'只读'}}</el-tag>
          <h4>告警与通知</h4>{{summary}}
        </el-tab-pane>
      </el-tabs>
      <section v-if="limited&&['preview','resources'].includes(tab)">
        <b>{{hostCount}}</b>
        <el-scrollbar max-height="160"><el-tag v-for="h in matched" :key="h.id">{{h.name}}</el-tag></el-scrollbar>
      </section>
    </template>
    <template #footer>
      <div class="bar"><small v-if="data">{{selected.length}} 项可选菜单 · {{Object.keys(grants).length}} 个模型 · {{hostCount}}</small>
        <el-button style="margin-left:auto" @click="cancel">取消</el-button>
        <el-button type="primary" :disabled="!data" :loading="saving" @click="save">保存全部权限</el-button>
      </div>
    </template>
  </el-drawer>
</template>
<script setup>
import {computed,ref,onMounted} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import api from '../../utils/api'
import AssetAccess from './AssetAccess.vue'
const {user}=defineProps({user:Object})
const emit=defineEmits(['close','saved'])
const url=id=>'/users/'+id+'/access'
const data=ref(null),failed=ref(false),saving=ref(false),tab=ref('menu')
const types=ref([]),meta=ref({}),grants=ref({}),inventory=ref(null)
const candidates=ref([]),source=ref(),suggestions=ref([]),limited=ref(false),r=ref({})
const levels=['未分类','信息','警告','一般严重','严重','灾难']
const can=p=>data.value.permissions.includes(p)
const reason=i=>i.reason
const selected=computed(()=>data.value.items.filter(i=>!reason(i)&&i.checked))
const groups=computed(()=>['常用功能','告警中心','监控中心'].map(name=>({
  name,items:data.value.items.filter(i=>(i.label.includes(' · ')?i.label.split(' · ')[0]:'常用功能')===name)
})))
const available=g=>g.items.filter(i=>!reason(i))
const all=g=>available(g).length>0&&available(g).every(i=>i.checked)
const some=g=>available(g).some(i=>i.checked)
const matched=computed(()=>inventory.value?.hosts.filter(h=>r.value.servers&&h.server||r.value.hosts.includes(h.id)||h.groups.some(g=>r.value.groups.includes(g)))||[])
const hostCount=computed(()=>!limited.value?'角色全局范围':inventory.value?'匹配 '+matched.value.length+' 台主机':'主机数待核实')
const summary=computed(()=>!limited.value?'沿用角色全局权限':[
  r.value.ack&&can('alert.acknowledge')&&'确认告警',r.value.close&&can('alert.close')&&'关闭告警',
  r.value.apm&&can('log.view')&&'关联 APM',r.value.notify?levels[r.value.severity]+'及以上站内提醒':'不提醒'
].filter(Boolean).join(' · '))
async function loadHosts(){inventory.value=(await api.get('/resources/settings')).data}
function applyRules(x){
  r.value={groups:[],hosts:[],servers:false,apm:false,notify:true,severity:3,...x,
    ack:x?.ack??x?.handle??false,close:x?.close??x?.handle??false}
}
let initial
function switchMode(){
  const items=data.value.items
  const alternate=data.value.alternate
  alternate.find(i=>i.key==='intel').checked=items.find(i=>i.key==='intel').checked
  data.value.items=alternate
  data.value.alternate=items
}
function fill(d){
  if(limited.value!==!!d.rules&&d!==data.value)switchMode()
  limited.value=!!d.rules
  applyRules(d.rules)
  grants.value=Object.fromEntries(Object.entries(d.grants).map(([id,v])=>[id,can('asset.edit')?v:'read']))
  for(const item of data.value.items) item.checked=!item.reason&&d.items.some(i=>i.key===item.key&&i.checked)
}
onMounted(async()=>{
  try{
    const [a,b,c]=await Promise.all([api.get(url(user.id)),api.get('/assets/types'),api.get('/assets/model-groups')])
    types.value=b.data;meta.value=c.data;data.value=a.data
    fill(a.data)
    initial=JSON.stringify(r.value)
    loadHosts().catch(()=>ElMessage.warning('未获取主机清单，仍可维护菜单和资产'))
  }catch{failed.value=true;data.value=null}
})
async function search(keyword){
  const result=await api.get('/users',{params:{keyword,page_size:100}})
  candidates.value=result.data.items.filter(u=>u.id!==user.id&&u.role!=='super_admin')
}
async function copy(){
  const d=(await api.get(url(source.value))).data
  await ElMessageBox.confirm('替换当前草稿的菜单、模型、监控范围和站内提醒，保留目标账号角色。保存后才生效。','复制权限')
  fill(d)
  if(!can('alert.acknowledge'))r.value.ack=false
  if(!can('alert.close'))r.value.close=false
  if(!can('log.view'))r.value.apm=false
  tab.value='preview'
}
async function suggest(){
  const rows=(await api.get('/resources/suggestions')).data
  suggestions.value=rows.filter(s=>{
    const users=inventory.value?.users.filter(u=>[u.name,u.login].includes(s.recipient))||[]
    return users.length===1&&users[0].id===user.id
  })
  if(!suggestions.value.length)ElMessage.info('没有能唯一匹配该账号的动作，请核对主机清单和接收人')
}
function cancel(){if(!saving.value)emit('close')}
async function save(){
  if(saving.value)return
  const changed=limited.value!==!!data.value.rules||JSON.stringify(r.value)!==initial
  if(changed&&limited.value&&!inventory.value)return ElMessage.warning('请先重新获取主机清单')
  saving.value=true
  try{
    if(changed)await ElMessageBox.confirm(limited.value?hostCount+'，范围外的主机告警不可见。':'将解除主机限制，恢复角色的全局访问范围。','确认监控范围',{type:'warning'})
    const rules=limited.value?(changed?{...r.value,handle:false}:data.value.rules):null
    await api.put(url(user.id),{revision:data.value.revision,grants:grants.value,menus:selected.value.map(i=>i.key),rules})
    ElMessage.success('权限已保存，用户刷新后更新菜单')
    emit('saved');emit('close')
  }finally{saving.value=false}
}
</script>
<style scoped>
.bar,.line{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.bar{margin-bottom:10px}
.line{padding:4px 0 4px 24px;justify-content:space-between;border-top:1px solid var(--el-border-color-lighter)}
section{padding:10px 16px;margin:12px 0;border:1px solid var(--el-border-color-light);border-radius:8px}
small,p{color:var(--el-text-color-secondary);line-height:1.7}
.el-tag{margin:4px}
</style>
