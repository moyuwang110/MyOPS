<template>
<main>
<header><b>MYOPS　/　我的运维工作台</b><span>{{auth.username}}</span><el-button @click="logout">退出</el-button></header>
<el-alert v-if="failed" title="资源加载失败，已隐藏旧数据，请重试" type="error" :closable="false"/>
<section><h2>我的告警</h2><el-tag>{{d.hosts.length}} 台授权主机</el-tag><el-tag type="danger" v-if="d.notices.length">{{d.notices.length}}{{d.notices.length===500?'+':''}} 条未确认提醒</el-tag>
<small>每分钟刷新 · {{stamp}}</small><el-button :loading="loading" @click="load">刷新</el-button></section>
<section><el-radio-group v-model="state" @change="change"><el-radio-button value="problem">未恢复</el-radio-button><el-radio-button value="resolved">已恢复</el-radio-button></el-radio-group>
<el-select clearable filterable placeholder="全部授权主机" style="width:250px" v-model="host" @change="change"><el-option v-for="h in d.hosts" :key="h.id" :value="h.id" :label="h.name+(h.enabled?'':'（停用）')"/></el-select>
<el-button v-if="host&&d.apm" @click="perf(host)">主机 APM</el-button></section>
<section v-if="host&&d.usage"><b>主机使用率</b><span v-for="(title,key) in {cpu:'CPU',memory:'内存',disk:'磁盘最高'}" :key="key">{{title}} {{d.usage[key]==null?'—':d.usage[key]+'%'}}</span></section>
<el-table :data="d.alerts" stripe empty-text="当前范围内没有告警">
<el-table-column label="发生时间" width="175"><template #default="{row}">{{date(row.time)}}</template></el-table-column>
<el-table-column prop="host" label="主机" min-width="145"/>
<el-table-column label="级别" width="115"><template #default="{row}"><el-tag :type="row.severity==='一般严重'?'warning':'danger'">{{row.severity}}</el-tag></template></el-table-column>
<el-table-column label="告警" min-width="260"><template #default="{row}"><b v-if="d.notices.includes(row.id)" style="color:#df4933">● </b>{{row.title}}</template></el-table-column>
<el-table-column label="处理" width="195"><template #default="{row}">
<el-button v-if="d.apm" link type="primary" @click="perf(row.hid)">APM</el-button>
<template v-if="state==='problem'"><small v-if="row.ack">已确认</small>
<el-button v-else-if="d.ack" link type="primary" @click="act(row,'ack')">确认</el-button>
<el-button v-if="d.close" link type="danger" @click="act(row,'close')">关闭</el-button></template>
</template></el-table-column></el-table>
<el-pagination layout="total,prev,pager,next" :page-size="30" :total="d.total" v-model:current-page="page" @current-change="load"/>
<el-dialog v-model="visible" title="关联 APM · 最近一小时" width="min(850px,95vw)">
<el-table :data="metrics.rows" :empty-text="metrics.reason||'暂无数据'"><el-table-column prop="name" label="服务"/><el-table-column prop="kind" label="类型"/><el-table-column prop="operation" label="操作"/><el-table-column prop="n" label="次数"/><el-table-column prop="errors" label="错误"/><el-table-column prop="p95" label="P95 (ms)"/></el-table>
</el-dialog>
</main>
</template>
<script setup>
import {ref,onMounted,onUnmounted} from 'vue'
import {ElMessageBox,ElNotification} from 'element-plus'
import api from '../utils/api'
import {useAuthStore} from '../stores/auth'
const auth=useAuthStore(),empty={hosts:[],alerts:[],notices:[],total:0},d=ref(empty),state=ref('problem'),page=ref(1),host=ref(''),visible=ref(false),metrics=ref({}),stamp=ref(''),loading=ref(false),failed=ref(false)
let timer,seq=0,previous
const date=s=>s?new Date(/Z|[+-]\d\d:\d\d$/.test(s)?s:s+'Z').toLocaleString():'—'
async function load(){
const id=++seq;loading.value=true
try{
const {data}=await api.get('/resources/desk',{params:{page:page.value,host:host.value||'',state:state.value}})
if(id!==seq)return
const count=data.notices.filter(i=>!previous?.has(i)).length
if(previous&&count)ElNotification.warning('新增 '+count+' 条待确认告警')
previous=new Set(data.notices);d.value=data;stamp.value=new Date().toLocaleTimeString();failed.value=false
}catch(e){if(id===seq){d.value=empty;failed.value=true;visible.value=false;if(e.response?.status===403)location.reload()}}
finally{if(id===seq)loading.value=false}}
function change(){page.value=1;load()}
async function perf(id){metrics.value=(await api.get('/resources/performance/'+id)).data;visible.value=true}
async function act(row,op){await ElMessageBox.confirm(row.host+' · '+row.title,op==='ack'?'确认并忽略该告警？':'在 MYOPS 中关闭该告警？');await api.post('/resources/event/'+encodeURIComponent(row.id)+'/'+op);await load()}
async function logout(){await auth.logout();location.hash='#/login'}
onMounted(()=>{load();timer=setInterval(()=>{if(!loading.value)load()},60000)})
onUnmounted(()=>{clearInterval(timer);seq++})
</script>
<style scoped>
main{max-width:1460px;margin:auto;padding:24px;background:var(--el-bg-color);color:var(--el-text-color-primary);height:100vh;overflow:auto;box-sizing:border-box}
header,section{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:18px}
header{padding-bottom:18px;border-bottom:1px solid var(--el-border-color)}b{color:var(--el-color-primary);margin-right:auto}section small{margin-left:auto;color:var(--el-text-color-secondary)}.el-pagination{margin-top:18px}
</style>
