<template>
<div class="page-container apm">
  <div class="page-head">
    <div class="line"><el-button v-if="source" @click="navigate('')">← 全部服务</el-button><h2 class="page-title">{{current?.name||'服务拓扑'}}</h2></div>
    <div class="line"><el-radio-group v-model="minutes" @change="load"><el-radio-button v-for="(v,k) in periods" :key="k" :value="v">{{k}}</el-radio-button></el-radio-group>
    <el-button :loading="busy" @click="load">刷新</el-button></div>
  </div>
  <el-alert v-if="error" title="数据更新失败，请检查采集服务" type="warning"/>
  <template v-if="!source">
   <div class="line filters"><el-input v-model.trim="term" clearable placeholder="搜索服务、主机或地址" style="max-width:320px"/><small>共 {{filtered.length}} 个对象 · {{stamp}} 更新</small></div>
   <div class="gallery">
    <button v-for="o in filtered" :key="o.id" class="preview" @click="navigate(o.id)">
     <div class="line"><b>{{o.name}}</b><span class="badge" :style="tone(o.main)">{{o.enabled?state(o.main):'已暂停'}}</span></div>
     <small>{{({local:'内置应用',http:'HTTP 拨测',otel:'链路上报'})[o.kind]}} · {{o.ip||'未绑定主机'}}</small>
     <svg viewBox="0 0 400 158" class="mini" aria-hidden="true">
      <path v-if="o.ip" d="M53 79 H177" stroke="#91a8c8" stroke-width="2" stroke-dasharray="5 4"/>
      <g v-if="o.ip"><rect x="18" y="57" width="67" height="44" rx="9" fill="#e2ecfc" stroke="#91b5e7"/>
      <path d="M41 69h21v8H41z M41 81h21v8H41z" fill="none" stroke="#397bdd" stroke-width="2"/>
      <text x="52" y="118">主机</text></g>
      <g v-for="(d,i) in o.children.slice(0,4)" :key="i" :transform="'translate(0,'+(79+(i-(Math.min(o.children.length,4)-1)/2)*36)+')'">
       <path :d="'M180 '+(-(i-(Math.min(o.children.length,4)-1)/2)*36)+' Q240 0 279 0'" :stroke="tone(d)['--tone']" fill="none" stroke-width="2"/>
       <rect x="275" y="-14" width="116" height="28" rx="7" fill="var(--el-bg-color)" :stroke="tone(d)['--tone']"/>
       <text x="333" y="4">{{d.target.length>15?d.target.slice(0,13)+'…':d.target}}</text>
      </g>
      <circle cx="176" cy="79" r="31" :fill="tone(o.main)['--tone']" fill-opacity=".12"/>
      <circle cx="176" cy="79" r="22" :fill="tone(o.main)['--tone']"/>
      <path d="M160 80h8l4-10 7 19 5-9h8" stroke="white" fill="none" stroke-width="2"/>
      <text x="176" y="123">{{o.kind==='http'?'拨测目标':'应用'}}</text>
      <text v-if="!o.children.length" x="320" y="83">{{o.kind==='http'?'仅检测可用性':'暂无依赖记录'}}</text>
     </svg>
     <div class="line values"><span>请求 <b>{{o.main.n||0}}</b></span><span>P95 <b>{{o.main.n?o.main.p95+' ms':'—'}}</b></span><span>依赖 <b>{{o.children.length}}</b></span></div>
     <div class="line foot"><small>{{o.main.errors||0}} 次失败</small><span>查看详情 →</span></div>
    </button>
   </div>
   <el-empty v-if="!filtered.length&&!busy" description="没有匹配的服务"/>
  </template>
  <template v-else-if="current">
  <div class="stats"><el-card v-for="[k,v] in cards" :key="k" shadow="never"><small>{{k}}</small><strong>{{v}}</strong></el-card></div>
  <ServiceGraph :object="current" :info="info" :root="root" :deps="deps" :tone="tone" @inspect="select"/>
  <small>主机信息为最近查询值。窗口内样本少于 10 次显示灰色，P95 达到 500 毫秒或失败率达到 1% 显示橙色，达到 2 秒或 5% 显示红色。</small>
  <div ref="records"></div>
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
  </template>
</div>
</template>
<script setup>
import {ref,computed,onMounted,onUnmounted} from 'vue'
import api from '../utils/api'
import {useRoute,useRouter} from 'vue-router'
import {watch,nextTick} from 'vue'
import ServiceGraph from './ServiceGraph.vue'
import {useAuthStore} from '../stores/auth'
const route=useRoute(),router=useRouter(),auth=useAuthStore()
const records=ref(),term=ref(''),info=ref({})
function navigate(id){router.push({path:'/apm',query:id?{source:id}:{}})}
const filtered=computed(()=>objects.value.filter(o=>[o.name,o.ip,o.host,o.alias].join(' ').toLowerCase().includes(term.value.toLowerCase())))
const source=computed(()=>String(route.query.source||'')),objects=ref([])
const current=computed(()=>objects.value.find(o=>o.id===source.value))
function switchSource(){chosen.value=null;data.value={nodes:[],routes:[],recent:[]};load()}
const periods={'近15分钟':15,'近1小时':60,'近6小时':360,'近24小时':1440}
const cols=[['n','调用次数'],['errors','失败次数'],['mean','平均毫秒'],['p95','P95 毫秒']]
const data=ref({nodes:[],routes:[],recent:[]}),minutes=ref(1440),chosen=ref(null),tab=ref('stats'),busy=ref(false),error=ref(false),stamp=ref(''),show=ref(false),detail=ref([])
const root=computed(()=>data.value.nodes.find(x=>x.kind==='server')||{target:current.value?.name||'MyOPS',kind:'server'})
const deps=computed(()=>data.value.nodes.filter(x=>x.kind!=='server'))
const cards=computed(()=>{const r=root.value;return [['业务请求',r.n||0],['响应时间 P95',r.n?r.p95+' 毫秒':'—'],['请求失败率',r.n?(100*r.errors/r.n).toFixed(2)+'%':'—'],['依赖服务',deps.value.length]]})
const rows=computed(()=>(tab.value==='stats'?data.value.routes:data.value.recent).filter(x=>!chosen.value||(x.target===chosen.value.target&&x.kind===chosen.value.kind)))
const total=computed(()=>Math.max(1,...detail.value.map(x=>x.ms+x.offset_ms)))
function state(d){return !d.n?'暂无数据':d.n<10?'样本不足':d.errors/d.n>=.05||d.p95>=2000?'严重':d.errors/d.n>=.01||d.p95>=500?'警告':'正常'}
function tone(d){return {'--tone':({'严重':'#dc4848','警告':'#da8500','正常':'#15976a'})[state(d)]||'#8896aa'}}
function select(d){chosen.value=d;tab.value='stats';nextTick(()=>records.value?.scrollIntoView({behavior:'smooth'}))}
async function open(row){detail.value=(await api.get('/apm',{params:{source:source.value,minutes:minutes.value,trace:row.trace}})).data;show.value=true}
let timer,seq=0
async function load(){
 const id=++seq,oid=source.value
 busy.value=true
 try{
  if(oid){
   if(auth.has('asset.view')) api.get('/apm/infra/'+encodeURIComponent(oid)).then(r=>{if(id===seq)info.value=r.data}).catch(()=>{if(id===seq)info.value={notes:['基础设施数据暂不可用']}})
   if(!objects.value.length)objects.value=(await api.get('/apm/objects')).data.map(o=>({...o,main:{},children:[]}))
   if(id!==seq)return
   if(!current.value){navigate('');return}
   const res=await api.get('/apm',{params:{minutes:minutes.value,source:oid}})
   if(id!==seq)return
   data.value=res.data
  }else{
   const res=await api.get('/apm/catalog',{params:{minutes:minutes.value}})
   if(id!==seq)return
   objects.value=res.data.map(o=>({...o,main:o.nodes.find(n=>n.kind==='server')||{},children:o.nodes.filter(n=>n.kind!=='server')}))
  }
  error.value=false;stamp.value=new Date().toLocaleTimeString('zh-CN')
 }catch{if(id===seq)error.value=true}finally{if(id===seq)busy.value=false}
}
watch(source,()=>{info.value={};show.value=false;tab.value='stats';switchSource()})
onMounted(()=>{load();timer=setInterval(()=>{if(!document.hidden&&!busy.value)load()},60000)})
onUnmounted(()=>clearInterval(timer))
</script>
<style scoped>
.stats,.map,.branch{display:grid;gap:14px}.stats{grid-template-columns:repeat(auto-fit,minmax(155px,1fr));margin:16px 0}.stats strong{display:block;font-size:24px;margin-top:8px}
.line{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
small,.empty{color:var(--el-text-color-secondary);font-size:12px}
.gallery{display:grid;gap:18px;grid-template-columns:repeat(auto-fill,minmax(min(365px,100%),1fr))}
.filters{margin:16px 0}.preview{text-align:left;padding:20px;cursor:pointer;background:var(--el-bg-color);border:1px solid var(--el-border-color-light);border-radius:12px;color:var(--el-text-color-primary);font:inherit;transition:.18s}
.preview:hover,.preview:focus-visible{border-color:var(--el-color-primary);box-shadow:var(--el-box-shadow-light);transform:translateY(-2px)}
.preview b{overflow-wrap:anywhere;font-size:16px}.preview .badge{color:var(--tone);padding:4px 9px;background:color-mix(in srgb,var(--tone) 10%,transparent);border-radius:14px;font-size:12px}
.mini{display:block;width:100%;margin:16px auto;background:radial-gradient(var(--el-border-color) 1px,transparent 1px) 0 0/14px 14px;border-radius:9px;background-color:var(--el-fill-color-lighter)}
.mini text{fill:var(--el-text-color-regular);font-size:12px;text-anchor:middle}
.values{font-size:12px}.foot{margin-top:16px;padding-top:13px;border-top:1px solid var(--el-border-color-lighter);font-size:13px;color:var(--el-color-primary)}
.page-head{flex-wrap:wrap;gap:12px}.water{margin:18px 0}.track{margin-top:8px;background:var(--el-fill-color);overflow:hidden}.track div{min-width:2px;height:9px}
</style>
