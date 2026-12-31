<template>
  <div v-if="range.max>range.min" class="width-grip" :class="[panel,{moving:!!drag}]"
       role="separator" aria-orientation="vertical" :aria-label="label" tabindex="0"
       :aria-valuemin="range.min" :aria-valuemax="range.max" :aria-valuenow="width"
       title="拖动调整宽度，双击恢复默认" @pointerdown="start" @pointermove="move"
       @pointerup="stop" @lostpointercapture="stop" @pointercancel="stop"
       @dblclick="reset" @keydown.left.prevent="step(-16)" @keydown.right.prevent="step(16)"
       @keydown.home.prevent="reset"/>
</template>
<script setup>
import {computed,ref,watch,onBeforeUnmount,onMounted} from 'vue'
import {limits,bounded} from '../utils/panelWidth'
const props=defineProps({panel:String,user:String,label:String})
const emit=defineEmits(['resize'])
const viewport=ref(window.innerWidth), drag=ref(null), preferred=ref(0)
const range=computed(()=>limits(props.panel,viewport.value))
const width=computed(()=>bounded(preferred.value,range.value))
const sign=props.panel==='sidebar'?1:-1
const key=computed(()=>'myops:width:'+props.user+':'+props.panel)
watch(key,k=>{
  try {preferred.value=Number(localStorage.getItem(k))} catch {preferred.value=0}
},{immediate:true})
watch(width,v=>emit('resize',v),{immediate:true})
function start(e){
  if(e.button!==0 || drag.value)return
  e.currentTarget.setPointerCapture(e.pointerId)
  drag.value={id:e.pointerId,x:e.clientX,width:width.value}
}
function move(e){
  const d=drag.value
  if(d && d.id===e.pointerId)preferred.value=bounded(Math.max(1,d.width+(e.clientX-d.x)*sign),range.value)
}
function stop(e){
  if(drag.value?.id!==e.pointerId)return
  drag.value=null
  persist()
}
function persist(){
  try {localStorage.setItem(key.value,String(preferred.value))} catch {}
  window.dispatchEvent(new Event('resize'))
}
function step(delta){preferred.value=bounded(width.value+sign*delta,range.value);persist()}
function reset(){preferred.value=0;persist()}
function resize(){viewport.value=window.innerWidth}
onMounted(()=>window.addEventListener('resize',resize))
onBeforeUnmount(()=>window.removeEventListener('resize',resize))
</script>
<style scoped>
.width-grip{position:absolute;top:0;bottom:0;width:10px;cursor:ew-resize;touch-action:none;user-select:none;z-index:5}
.width-grip.sidebar{right:0}
.width-grip.detail{left:0}
.width-grip::after{content:'';position:absolute;top:calc(50% - 24px);height:48px;left:3px;width:4px;background:var(--el-border-color-darker);border-radius:4px}
.width-grip:hover::after,.width-grip:focus-visible::after,.width-grip.moving::after{background:var(--el-color-primary)}
.width-grip:hover,.width-grip.moving{background:var(--el-color-primary-light-9)}
</style>
