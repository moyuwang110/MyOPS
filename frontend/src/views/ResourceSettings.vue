<template>
<el-card v-if="auth.isAdmin" shadow="never" style="margin-bottom:18px">
<div class="bar"><strong>资源授权</strong><el-button @click="load" :loading="busy">刷新</el-button>
<el-button type="primary" plain @click="preview">从 Zabbix 导入建议</el-button></div>
<p>按主机授权，包含该主机的所有告警。限制后保留资产中心、日志中心和知识库，告警与关联 APM 按授权范围展示。</p>
<el-table :data="data.users" v-loading="busy">
<el-table-column label="用户"><template #default="{row}">{{row.name}} · {{row.login}}</template></el-table-column>
<el-table-column label="资源范围" min-width="200"><template #default="{row}">{{row.rules?describe(row.rules):'沿用原角色（未限制）'}}</template></el-table-column>
<el-table-column label="主机数" width="90"><template #default="{row}">{{row.rules?matched(row.rules).length:'—'}}</template></el-table-column>
<el-table-column label="权限上限"><template #default="{row}">{{row.rules?['查看',row.rules.handle&&'处置',row.rules.apm&&'APM',row.rules.notify&&'提醒'].filter(Boolean).join(' · '):'沿用原角色'}}</template></el-table-column>
<el-table-column label="操作" width="180"><template #default="{row}">
<el-button link type="primary" @click="edit(row)">资源授权</el-button>
<el-button link type="danger" v-if="row.rules" @click="reset(row)">解除限制</el-button></template></el-table-column>
</el-table>
<el-dialog v-model="show" title="Zabbix 动作预览" width="min(780px,94vw)">
<p>仅提取启用动作中的直接接收人、主机范围与最低等级。不会修改微信、维护期或升级策略。</p>
<el-table :data="suggestions"><el-table-column prop="name" label="动作"/><el-table-column prop="recipient" label="接收人"/>
<el-table-column label="范围"><template #default="{row}">{{describe(row.rules)}}</template></el-table-column>
<el-table-column label="操作"><template #default="{row}"><el-button link type="primary" :disabled="!find(row)" @click="edit(find(row),row.rules)">{{find(row)?'填写草稿':'无唯一同名用户'}}</el-button></template></el-table-column></el-table>
</el-dialog>
<el-drawer v-model="open" :title="'资源授权 · '+user.name" size="min(520px,96vw)">
<el-form label-position="top">
<el-form-item label="动态范围"><el-checkbox v-model="r.servers">全部服务器（Windows / Linux Agent 模板）</el-checkbox></el-form-item>
<el-form-item label="Zabbix 主机组"><el-select v-model="r.groups" multiple filterable clearable><el-option v-for="g in data.groups" :key="g.groupid" :value="g.groupid" :label="g.name"/></el-select></el-form-item>
<el-form-item label="额外主机"><el-select v-model="r.hosts" multiple filterable clearable><el-option v-for="h in data.hosts" :key="h.id" :value="h.id" :label="h.name"/></el-select></el-form-item>
<el-checkbox v-model="r.handle">确认和关闭告警</el-checkbox><el-checkbox v-model="r.apm">关联 APM 摘要</el-checkbox>
<p>实际权限仍受角色限制。范围取并集，空范围不显示任何主机告警。</p>
<el-checkbox v-model="r.notify">工作台站内提醒</el-checkbox>
<el-select v-if="r.notify" v-model="r.severity"><el-option v-for="(s,i) in levels" :key="i" :value="i" :label="s+'及以上'"/></el-select>
<h4>匹配 {{matched(r).length}} 台主机</h4>
<el-scrollbar max-height="150"><el-tag v-for="h in matched(r)" :key="h.id" style="margin:3px">{{h.name}}</el-tag></el-scrollbar>
</el-form>
<template #footer><el-button @click="open=false">取消</el-button><el-button type="primary" @click="save">保存并限制范围</el-button></template>
</el-drawer>
</el-card>
</template>
<script setup>
import {ref,onMounted} from 'vue'
import {ElMessageBox,ElMessage} from 'element-plus'
import api from '../utils/api'
import {useAuthStore} from '../stores/auth'
const auth=useAuthStore(),data=ref({hosts:[],groups:[],users:[]}),busy=ref(false),show=ref(false),open=ref(false),suggestions=ref([]),user=ref({}),r=ref({groups:[],hosts:[]})
const levels=['未分类','信息','警告','一般严重','严重','灾难']
const matched=x=>data.value.hosts.filter(h=>x.servers&&h.server||x.hosts.includes(h.id)||h.groups.some(g=>x.groups.includes(g)))
const describe=x=>[x.servers&&'全部服务器',...x.groups.map(id=>data.value.groups.find(g=>g.groupid===id)?.name||'#'+id),...x.hosts.map(id=>data.value.hosts.find(h=>h.id===id)?.name||'#'+id)].filter(Boolean).join('、')||'无资源'
function find(s){const a=data.value.users.filter(u=>[u.login,u.name].includes(s.recipient));return a.length===1?a[0]:null}
async function load(){busy.value=true;try{data.value=(await api.get('/resources/settings')).data}finally{busy.value=false}}
onMounted(()=>auth.isAdmin&&load())
async function preview(){suggestions.value=(await api.get('/resources/suggestions')).data;show.value=true}
function edit(u,x){user.value=u;r.value=JSON.parse(JSON.stringify(x||u.rules||{groups:[],hosts:[],servers:false,handle:false,apm:false,notify:true,severity:3}));show.value=false;open.value=true}
async function save(){
await ElMessageBox.confirm('将 '+user.value.name+' 限制到 '+matched(r.value).length+' 台主机，资产、日志和知识库仍可访问。确认覆盖该用户的范围？','确认授权')
await api.put('/resources/settings/'+user.value.id,r.value);open.value=false;ElMessage.success('已保存');await load()}
async function reset(u){await ElMessageBox.confirm('解除后 '+u.name+' 将恢复原角色的全局访问范围。','解除资源限制',{type:'warning'});await api.delete('/resources/settings/'+u.id);await load()}
</script>
<style scoped>.bar{display:flex;align-items:center;gap:10px}.bar strong{margin-right:auto}p{font-size:13px;color:var(--el-text-color-secondary);line-height:1.65}</style>
