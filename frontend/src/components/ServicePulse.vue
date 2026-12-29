<template>
  <el-card shadow="never" class="pulse" v-if="failed || cards.length">
    <div class="card-header-flex">
      <span>服务健康 <small>近 1 小时 · 优先显示异常服务</small></span>
      <el-link type="primary" @click="$router.push('/apm')">全部拓扑</el-link>
    </div>
    <small v-if="failed">暂时无法获取服务数据</small>
    <div class="pulses" v-else>
      <button v-for="item in cards" :key="item.id" :style="tone(item.main)"
              @click="$router.push({path:'/apm',query:{source:item.id}})">
        <div><strong>{{item.name}}</strong><b>{{state(item.main)}}</b></div>
        <small>{{item.main.n||0}} 次请求 · {{item.main.errors||0}} 次失败 · P95 {{item.main.n ? item.main.p95+' ms':'—'}}</small>
        <div class="dependency"><span>{{item.ip||'未关联主机'}}</span> → <span>{{item.children.length?item.children.length+' 个下游':item.kind==='http'?'网站拨测':'应用入口'}}</span></div>
      </button>
    </div>
  </el-card>
</template>
<script setup>
import {ref,onMounted,onUnmounted} from 'vue'
import api from '../utils/api'
import {state,tone,serviceCards} from '../utils/apmHealth'
const failed=ref(false),cards=ref([])
const order=['严重','警告','样本不足','正常','暂无数据']
let timer,busy=false
async function load(){
  if(busy) return
  busy=true
  try {
    const {data}=await api.get('/apm/catalog',{params:{minutes:60}})
    cards.value=serviceCards(data.filter(o=>o.enabled)).sort((a,b)=>
      order.indexOf(state(a.main))-order.indexOf(state(b.main))).slice(0,4)
    failed.value=false
  } catch { failed.value=true }
  finally {busy=false}
}
onMounted(()=>{load();timer=setInterval(()=>{if(!document.hidden)load()},60000)})
onUnmounted(()=>clearInterval(timer))
defineExpose({load})
</script>
<style scoped>
.pulses{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr));gap:12px;margin-top:12px}
button{background:var(--el-fill-color-lighter);border:1px solid var(--el-border-color-light);border-radius:9px;padding:13px;text-align:left;color:inherit;cursor:pointer;font:inherit}
button:hover{border-color:var(--tone)}
button div{display:flex;justify-content:space-between;gap:8px;align-items:center}
strong{overflow-wrap:anywhere;font-size:14px}
b{color:var(--tone);white-space:nowrap;font-size:12px}
small{color:var(--el-text-color-secondary);font-weight:400;font-size:12px;line-height:2}
.dependency{justify-content:start;font-size:12px;color:var(--el-text-color-regular);margin-top:5px}
.dependency span{border:1px solid var(--el-border-color-light);background:var(--el-bg-color);padding:3px 8px;border-radius:5px}
</style>
