<template>
  <div v-if="kind==='vdisk'" class="disks">
    <div v-for="(disk,i) in disks" :key="i" class="drive">
      <span>磁盘 {{i+1}}</span>
      <el-select :model-value="disk" filterable allow-create default-first-option :aria-label="'磁盘 '+(i+1)" @change="v=>setDisk(i,v)">
        <el-option v-for="o in withCurrent(disk)" :key="o" :value="o" :label="capacity(o)"/>
      </el-select>
      <el-button link type="danger" :aria-label="'移除磁盘 '+(i+1)" @click="emit('update:modelValue',disks.filter((_,n)=>n!==i))">移除</el-button>
    </div>
    <el-select :key="disks.length" :model-value="null" placeholder="＋ 添加磁盘，可输入容量后回车" filterable allow-create default-first-option
               @change="v=>setDisk(disks.length,v)">
      <el-option v-for="o in options" :key="o" :value="o" :label="capacity(o)"/>
    </el-select>
  </div>
  <el-select v-else-if="kind==='firewallPort'" multiple filterable allow-create default-first-option clearable
             :reserve-keyword="false" placeholder="选择端口，或输入端口、协议名称后回车"
             :model-value="items(modelValue)" @change="v=>emit('update:modelValue',v)">
    <el-option v-for="o in [...new Set([...items(modelValue), ...options])]" :key="o" :label="String(o)" :value="o"/>
  </el-select>
  <el-select v-else :model-value="modelValue" filterable clearable :allow-create="attr.data_type!=='enum'"
             default-first-option :placeholder="hint" @change="setScalar">
    <el-option v-for="o in withCurrent(modelValue)" :key="o" :value="o" :label="kind==='ram_size'?capacity(o):String(o)"/>
  </el-select>
</template>
<script setup>
import {computed} from 'vue'
import {ElMessage} from 'element-plus'
import {choices,capacity,items,sizeValue} from './serverSpecs'
const props=defineProps({kind:String,attr:Object,modelValue:[Array,String,Number]})
const emit=defineEmits(['update:modelValue'])
const disks=computed(()=>items(props.modelValue))
const options=computed(()=>choices(props.kind,props.attr).map(v=>props.kind==='cpu_count'?Number(v):v))
const hint=computed(()=>({os:'搜索操作系统',ram_size:'选择或输入内存容量，默认单位 G',cpu_count:'选择或输入 CPU 数量'})[props.kind])
function withCurrent(value){
  const list=options.value
  return value==null || value==='' || list.includes(value) ? list : [...list,value]
}
function setDisk(i,value){
  const size=sizeValue(value)
  if(!size)return ElMessage.warning('请输入正数容量，例如 100G 或 1.5TB')
  const next=[...disks.value]
  next[i]=size
  emit('update:modelValue',next)
}
function setScalar(value){
  if(value==null || value==='')return emit('update:modelValue',props.kind==='cpu_count'?null:'')
  if(props.kind==='cpu_count'){
    value=Number(value)
    if(!Number.isSafeInteger(value)||value<1)return ElMessage.warning('CPU 数量须为正整数')
  }
  if(props.kind==='ram_size'){
    value=sizeValue(value)
    if(!value)return ElMessage.warning('请输入正数容量，例如 16G 或 1.5TB')
  }
  emit('update:modelValue',value)
}
</script>
<style scoped>
.disks{display:grid;gap:7px;width:100%}
.drive{display:grid;grid-template-columns:60px minmax(0,1fr) 40px;align-items:center;gap:8px}
.drive span{color:var(--el-text-color-secondary)}
</style>
