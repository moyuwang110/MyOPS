<template>
  <span v-if="!labels.length">-</span>
  <span v-else class="spec-tags">
    <el-tag v-for="(s,i) in shown" :key="i" size="small" round :type="disk?'primary':'success'">{{s}}</el-tag>
    <el-popover v-if="shown.length<labels.length" placement="top" :width="320">
      <template #reference><el-tag size="small" round type="info" tabindex="0">+{{labels.length-shown.length}}</el-tag></template>
      <div class="spec-tags all">
        <el-tag v-for="(s,i) in labels" :key="i" size="small" round :type="disk?'primary':'success'">{{s}}</el-tag>
      </div>
    </el-popover>
  </span>
</template>
<script setup>
import {computed} from 'vue'
import {capacity,items} from './serverSpecs'
const props=defineProps({value:[String,Number,Array],disk:Boolean,compact:Boolean})
const labels=computed(()=>items(props.value).map(v=>props.disk?capacity(v):String(v)))
const shown=computed(()=>props.compact?labels.value.slice(0,2):labels.value)
</script>
<style scoped>
.spec-tags{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.spec-tags :deep(.el-tag){max-width:100%;height:auto;min-height:20px;white-space:normal;overflow-wrap:anywhere;line-height:18px}
.all{max-height:240px;overflow:auto}
</style>
