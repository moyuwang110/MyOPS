<template>
  <div class="map-tools">
    <span>← 上游 {{count('in')}}</span>
    <el-button link @click="reset">复位</el-button>
    <span>下游 {{count('out')}} →</span>
  </div>
  <div class="viewport" ref="viewport">
    <div class="canvas" :key="version">
      <RelationBranch v-if="direction!=='out' && left && incoming.length" :groups="incoming" side="in" :path="[asset.id]"
        :types="types" :labels="labels" @visit="$emit('visit',$event)"/>
      <div ref="center" class="focus">
        <button v-if="direction!=='out' && incoming.length" aria-label="切换上游" @click="left=!left;align()">{{left?'−':'+'}}</button>
        <div>
          <small>{{asset.type_name || types[asset.type_code]}}</small>
          <strong>{{asset.name}}</strong>
        </div>
        <button v-if="direction!=='in' && outgoing.length" aria-label="切换下游" @click="right=!right;align()">{{right?'−':'+'}}</button>
      </div>
      <RelationBranch v-if="direction!=='in' && right && outgoing.length" :groups="outgoing" side="out" :path="[asset.id]"
        :types="types" :labels="labels" @visit="$emit('visit',$event)"/>
    </div>
  </div>
  <p>{{ groups.length ? '点击 ＋ 逐层展开，点击资产名称查看详情。' : '暂无可见关系' }}</p>
</template>
<script setup>
import {computed,ref,nextTick,watch} from 'vue'
import RelationBranch from './RelationBranch.vue'
import {branches} from './assetGraph'
const props=defineProps({asset:Object,types:Object,labels:Object,direction:{type:String,default:'both'}})
defineEmits(['visit'])
const groups=computed(()=>branches(props.asset.relations||[],props.asset.id,props.labels,props.types,props.direction))
const incoming=computed(()=>groups.value.filter(g=>!g.out)), outgoing=computed(()=>groups.value.filter(g=>g.out))
const count=dir=>(dir==='in'?incoming:outgoing).value.reduce((s,g)=>s+g.items.length,0)
const left=ref(true),right=ref(true),version=ref(0),viewport=ref(),center=ref()
async function align(){
  await nextTick()
  const view=viewport.value, node=center.value
  if(!view || !node)return
  view.scrollLeft=node.offsetLeft+(node.offsetWidth-view.clientWidth)/2
  view.scrollTop=node.offsetTop+(node.offsetHeight-view.clientHeight)/2
}
function reset(){version.value++;left.value=right.value=true;align()}
watch(()=>[props.asset.id,props.direction],reset,{immediate:true})
</script>
<style scoped>
.map-tools{display:flex;justify-content:space-between;align-items:center;font-size:13px;padding:6px 0;color:var(--el-text-color-regular)}
.viewport{position:relative;overflow:auto;max-height:var(--graph-height,365px);border:1px solid var(--el-border-color-light);border-radius:9px;background:radial-gradient(var(--el-border-color-light) 1px,transparent 1px) 0 0/16px 16px var(--el-fill-color-lighter)}
.canvas{display:flex;align-items:center;justify-content:center;gap:16px;width:max-content;min-width:100%;min-height:var(--graph-min,162px);padding:18px;box-sizing:border-box}
.focus{display:flex;align-items:center;color:white;border-radius:8px;background:#2865be;padding:10px 4px;text-align:center;box-shadow:0 4px 12px #174e9426;position:relative}
.focus:not(:first-child):before,.focus:not(:last-child):after{content:'';position:absolute;top:50%;width:16px;border-top:1px solid #8faad0}
.focus:before{right:100%}.focus:after{left:100%}
.focus div{width:132px;overflow-wrap:anywhere}
strong{display:block;margin-top:4px;font-size:14px}
button{color:white;background:#ffffff24;border:none;border-radius:50%;font-size:16px;width:22px;height:22px;cursor:pointer}
p,small{font-size:12px;opacity:.85}
</style>
