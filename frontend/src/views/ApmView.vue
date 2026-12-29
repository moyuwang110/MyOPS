<template>
<div class="page-container apm">
  <div class="page-head"><h2 class="page-title">应用性能</h2><el-select v-model="source" style="width:200px" @change="switchSource"><el-option v-for="o in objects" :key="o.id" :value="o.id" :label="o.name"/></el-select><div>
  <el-radio-group v-model="minutes" @change="load"><el-radio-button v-for="(v,k) in periods" :key="k" :value="v">{{k}}</el-radio-button></el-radio-group>
  <el-button style="margin-left:12px" :loading="busy" @click="load">刷新</el-button></div></div>
  <el-alert v-if="error" title="数据更新失败，当前保留上次结果" type="warning"/>
  <el-alert v-if="current" :closable="false" type="info" :title="'承载主机 · '+(current.alias||current.host||'未关联')+'　'+(current.ip||'')+'　'+(current.enabled?'':'采集已暂停')"/>
  <div class="stats"><el-card v-for="[k,v] in cards" :key="k" shadow="never"><small>{{k}}</small><strong>{{v}}</strong></el-card></div>
  <el-card shadow="never">
   <div class="line"><b>服务依赖拓扑</b><small>{{stamp}} · 每分钟更新 · 点击节点或连线查看详情</small></div>
   <div class="map">
    <button class="node root" :style="tone(root)" @click="select(root)"><b>{{current?.name}}</b><span>请求入口 · {{state(root)}}</span><small>{{root.n||0}} 次请求</small></button>
    <div class="branches">
     <div v-if="!deps.length" class="empty">尚无下游调用记录</div>
     <div class="branch" v-for="d in deps" :key="d.kind+d.target" :style="tone(d)">
      <button class="edge" @click="select(d)"><span>{{d.n}} 次 · P95 {{d.p95}} 毫秒</span></button>
      <button class="node" @click="select(d)"><b>{{d.target}}</b><span>{{d.kind==='db'?'数据库':d.kind==='mq'?'消息中间件':'外部接口'}} · {{state(d)}}</span><small>失败 {{d.errors}} 次</small></button>
     </div>
    </div>
   </div>
   <small>最近窗口内的调用关系。样本不足 10 次显示灰色。错误率达到 1% 或 P95 达到 500 毫秒显示橙色，达到 5% 或 2 秒显示红色。</small>
  </el-card>
  <el-card shadow="never" style="margin-top:16px">
   <div class="line"><b>{{chosen?.target || '全部服务'}} · 调用分析</b><el-button link type="primary" @click="chosen=null">查看全部</el-button></div>
   <el-tabs v-model="tab"><el-tab-pane label="接口与依赖" name="stats"/><el-tab-pane label="最近链路" name="calls"/></el-tabs>
   <el-table :data="rows" max-height="450" stripe empty-text="所选时间内没有匹配的调用">
    <el-table-column v-if="tab==='calls'" prop="at_time" label="时间" width="100"/>
    <el-table-column prop="route" label="来源接口" min-width="240" show-overflow-tooltip/>
    <el-table-column prop="target" label="调用目标" min-width="160"/>
    <el-table-column prop="operation" label="操作" width="100"/>
    <template v-if="tab==='stats'">
     <el-table-column v-for="[p,k] in cols" :key="p" :prop="p" :label="k" width="125" sortable/>
    </template>
    <template v-else><el-table-column prop="ms" label="耗时（毫秒）" width="130"/>
     <el-table-column label="结果"><template #default="{row}">{{row.failed?'失败':'完成'}} {{row.code||''}}</template></el-table-column>
     <el-table-column label="详情"><template #default="{row}"><el-button link type="primary" @click="open(row)">查看链路</el-button></template></el-table-column>
    </template>
   </el-table>
   <small>最多展示调用量前 1000 组及最近 300 条记录。数据库只记录操作类型，不采集参数。</small>
  </el-card>
  <el-drawer v-model="show" title="调用耗时分布" size="55%">
   <el-empty v-if="!detail.length" description="该链路暂不可用"/>
   <div v-for="(s,i) in detail" :key="i" class="water"><div class="line"><b>{{s.target}} · {{s.kind==='server'?s.route:s.operation}}</b><span>{{s.ms}} 毫秒 {{s.failed?'失败':''}}</span></div>
   <div class="track"><div :style="{marginLeft:s.offset_ms/total*100+'%',width:s.ms/total*100+'%',background:s.failed?'#e35757':s.kind==='server'?'#377fea':'#13a589'}"/></div></div>
  </el-drawer>
</div>
</template>
<script setup>
import {ref,computed,onMounted,onUnmounted} from 'vue'
import api from '../utils/api'
import {useRoute} from 'vue-router'
const source=ref(useRoute().query.source||'MyOPS'),objects=ref([])
const current=computed(()=>objects.value.find(o=>o.id===source.value))
function switchSource(){chosen.value=null;data.value={nodes:[],routes:[],recent:[]};load()}
const periods={'近15分钟':15,'近1小时':60,'近6小时':360,'近24小时':1440}
const cols=[['n','调用次数'],['errors','失败次数'],['mean','平均毫秒'],['p95','P95 毫秒']]
const data=ref({nodes:[],routes:[],recent:[]}),minutes=ref(60),chosen=ref(null),tab=ref('stats'),busy=ref(false),error=ref(false),stamp=ref(''),show=ref(false),detail=ref([])
const root=computed(()=>data.value.nodes.find(x=>x.kind==='server')||{target:current.value?.name||'MyOPS',kind:'server'})
const deps=computed(()=>data.value.nodes.filter(x=>x.kind!=='server'))
const cards=computed(()=>{const r=root.value;return [['业务请求',r.n||0],['响应时间 P95',r.n?r.p95+' 毫秒':'—'],['请求失败率',r.n?(100*r.errors/r.n).toFixed(2)+'%':'—'],['依赖服务',deps.value.length]]})
const rows=computed(()=>(tab.value==='stats'?data.value.routes:data.value.recent).filter(x=>!chosen.value||(x.target===chosen.value.target&&x.kind===chosen.value.kind)))
const total=computed(()=>Math.max(1,...detail.value.map(x=>x.ms+x.offset_ms)))
function state(d){return !d.n?'暂无数据':d.n<10?'样本不足':d.errors/d.n>=.05||d.p95>=2000?'严重':d.errors/d.n>=.01||d.p95>=500?'警告':'正常'}
function tone(d){return {'--tone':({'严重':'#dc4848','警告':'#da8500','正常':'#15976a'})[state(d)]||'#8896aa'}}
function select(d){chosen.value=d;tab.value='stats'}
async function open(row){detail.value=(await api.get('/apm',{params:{source:source.value,minutes:minutes.value,trace:row.trace}})).data;show.value=true}
let timer,seq=0
async function load(){const id=++seq;busy.value=true
 try{const res=await api.get('/apm',{params:{minutes:minutes.value,source:source.value}});if(id!==seq)return
 data.value=res.data;error.value=false;stamp.value=new Date().toLocaleTimeString('zh-CN')}
 catch{error.value=true}finally{if(id===seq)busy.value=false}}
onMounted(async()=>{objects.value=(await api.get('/apm/objects')).data;if(!current.value)source.value='MyOPS';load();timer=setInterval(()=>{if(!document.hidden&&!busy.value)load()},60000)})
onUnmounted(()=>clearInterval(timer))
</script>
<style scoped>
.stats,.map,.branch{display:grid;gap:14px}.stats{grid-template-columns:repeat(auto-fit,minmax(155px,1fr));margin:16px 0}.stats strong{display:block;font-size:24px;margin-top:8px}
.line{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
small,.empty{color:var(--el-text-color-secondary);font-size:12px}
.map{grid-template-columns:30% 70%;gap:0;align-items:center;background:radial-gradient(var(--el-border-color) 1px,transparent 1px) 0 0/18px 18px;padding:26px 5%;margin:16px 0;overflow:auto}
button{cursor:pointer;color:inherit;font:inherit;border:none;background:none}
.node{border:1px solid var(--tone);border-left:5px solid var(--tone);border-radius:10px;padding:16px;background:var(--el-bg-color);text-align:left;display:grid;gap:6px;overflow-wrap:anywhere}
.node span{color:var(--tone);font-size:13px}.node:hover{box-shadow:var(--el-box-shadow-light)}
.branch{grid-template-columns:52% 48%;gap:0;align-items:center;position:relative;padding:7px 0 7px 5%}
.branch:before{content:'';position:absolute;left:5%;top:0;bottom:0;border-left:1px solid var(--el-border-color-darker)}
.branch:first-child:before{top:50%}.branch:last-child:before{bottom:50%}
.branches{position:relative}.branches:before{content:'';position:absolute;left:0;top:50%;width:5%;border-top:1px solid var(--el-border-color-darker)}
.edge{position:relative;font-size:12px;color:var(--tone);padding:10px 2px;min-height:48px}
.edge:before{content:'';position:absolute;left:0;right:0;top:50%;border-top:2px solid var(--tone)}
.edge:after{content:'';position:absolute;right:0;top:calc(50% - 4px);border:5px solid transparent;border-left-color:var(--tone)}
.edge span{position:relative;background:var(--el-bg-color);padding:4px}.edge:hover span{text-decoration:underline}
.empty{padding:30px}.water{margin:18px 0}.track{margin-top:8px;background:var(--el-fill-color);overflow:hidden}.track div{min-width:2px;height:9px;border-radius:4px}
@media(max-width:850px){.map{grid-template-columns:150px 390px;padding:16px}.stats{grid-template-columns:1fr 1fr}}
</style>
