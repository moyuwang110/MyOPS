<template>
  <div class="branch" :class="{left:side==='in'}">
    <div v-for="g in groups" :key="g.key" class="cluster">
      <button class="caption" @click="closed[g.key]=!closed[g.key]" :aria-expanded="!closed[g.key]">
        {{closed[g.key]?'▸':'▾'}} {{g.label}} · {{g.type}} ({{g.items.length}})
      </button>
      <template v-if="!closed[g.key]">
        <div class="line" v-for="item in g.items.slice(0,limits[g.key]||6)" :key="item.edge.id">
          <div class="node">
            <button class="name" :title="item.name+' #'+item.id" @click="$emit('visit',item)">{{item.name}}</button>
            <small v-if="path.includes(item.id)" title="已在当前路径">回环</small>
            <button v-else class="toggle" :aria-expanded="!!opened[item.edge.id]" :aria-label="(opened[item.edge.id]?'收起':'展开')+item.name"
                    @click="toggle(item)">{{opened[item.edge.id]?'−':'+'}}</button>
          </div>
          <template v-if="opened[item.edge.id]">
            <small v-if="busy[item.id]">加载中</small>
            <button v-else-if="failed[item.id]" @click="fetchRows(item.id)">重试</button>
            <RelationBranch v-else-if="children[item.id]?.length" :groups="children[item.id]" :side="side"
              :types="types" :labels="labels" :path="[...path,item.id]" @visit="$emit('visit',$event)"/>
            <small v-else>无更多关系</small>
          </template>
        </div>
        <button class="more" v-if="g.items.length>(limits[g.key]||6)" @click="limits[g.key]=(limits[g.key]||6)+12">展开更多</button>
      </template>
    </div>
  </div>
</template>
<script setup>
import { reactive,nextTick } from 'vue'
import api from '../../utils/api'
import {branches} from './assetGraph'
const props=defineProps({groups:Array,side:String,types:Object,labels:Object,path:Array})
defineEmits(['visit'])
const closed=reactive({}), limits=reactive({}), opened=reactive({})
const children=reactive({}), busy=reactive({}), failed=reactive({})
async function fetchRows(id){
  if(busy[id])return
  busy[id]=true
  failed[id]=false
  try {
    const {data}=await api.get('/assets/instances/'+id+'/relations')
    children[id]=branches(data,id,props.labels,props.types,props.side)
  } catch {failed[id]=true}
  finally {busy[id]=false}
}
async function toggle(item){
  const key=item.edge.id
  const anchor=document.activeElement
  opened[key]=!opened[key]
  if(opened[key] && !children[item.id]) await fetchRows(item.id)
  await nextTick()
  anchor?.closest('.line')?.scrollIntoView({block:'nearest',inline:'nearest'})
}
</script>
<style scoped>
.branch{display:flex;flex-direction:column;gap:12px;position:relative;min-width:174px}
.cluster{display:flex;flex-direction:column;align-items:flex-start;gap:5px;border-left:1px solid #b6c9e4;padding-left:16px}
.left>.cluster{align-items:flex-end;border-left:0;border-right:1px solid #b6c9e4;padding:0 16px 0 0}
.line,.node{display:flex;align-items:center;position:relative;gap:16px}
.left>.cluster>.line,.left>.cluster>.line>.node{flex-direction:row-reverse}
.node{border:1px solid var(--el-border-color);border-radius:6px;background:var(--el-bg-color);width:164px;gap:2px}
.node:before,.node:has(+ .branch):after{content:'';position:absolute;left:-17px;top:50%;width:16px;border-top:1px solid #b6c9e4}
.node:has(+ .branch):after{left:100%}
.left>.cluster>.line>.node:before{left:100%}
.left>.cluster>.line>.node:after{left:-17px}
button{background:none;cursor:pointer;border:0;color:inherit;padding:5px;font-size:12px}
.caption,.more,.toggle{color:var(--el-color-primary);font-weight:600}
.left>.cluster>.caption{color:var(--el-color-success-dark-2)}
.name{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:9px;font-size:13px}
.name:hover,.toggle:hover{background:var(--el-color-primary-light-9);color:var(--el-color-primary)}
.toggle{font-size:17px;width:28px}
small{color:var(--el-text-color-secondary);white-space:nowrap}
</style>
