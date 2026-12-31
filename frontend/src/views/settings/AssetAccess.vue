<template>
<div>
        <div class="summary">
          <el-input v-model="term" clearable placeholder="搜索分组、模型或编码" style="max-width:280px"/>
          <span>已授权 {{ Object.keys(grants).length }} / {{ types.length }} 个模型</span>
        </div>
        <p>未授权的模型对用户隐藏。整组设置仅应用于当前组内已有模型。</p>
        <el-alert v-if="!canWrite" title="该角色仅支持只读权限" :closable="false"/>
        <section v-for="group in groups" :key="group.id">
          <header>
            <strong>{{ group.name }} · {{ group.models.length }}</strong>
            <el-button-group v-if="!term.trim()">
              <el-button v-for="mode in modes" :key="mode.value" size="small"
                         @click="group.models.forEach(t=>set(t.id,mode.value))">整组{{ mode.label }}</el-button>
            </el-button-group>
          </header>
          <div v-for="t in group.models" :key="t.id" class="model">
            <span>{{ t.name }}</span>
            <el-radio-group size="small" :model-value="grants[t.id] || 'none'" @change="v=>set(t.id,v)">
              <el-radio-button v-for="mode in modes" :key="mode.value" :value="mode.value">{{ mode.label }}</el-radio-button>
            </el-radio-group>
          </div>
        </section>
        <el-empty v-if="!groups.length" description="没有匹配的模型"/>
</div>
</template>
<script setup>
import {computed, ref, toRefs} from 'vue'
import {buildGroups} from '../assets/assetMenu'
const props=defineProps({types:Array,meta:Object,grants:Object,canWrite:Boolean})
const {types,meta,grants,canWrite}=toRefs(props)
const term=ref('')
const groups = computed(() => buildGroups(types.value, meta.value, term.value))
const modes = computed(() => [
  {value:'none',label:'未授权'}, {value:'read',label:'只读'}, {value:'write',label:'读写'}
].slice(0, canWrite.value ? 3 : 2))
function set(id, value) {
  if (value === 'none') delete grants.value[id]
  else grants.value[id] = value
}
</script>
<style scoped>
.summary, header, .model { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap }
.summary, p { font-size:13px; color:var(--el-text-color-regular) }
section { margin:16px 0; border:1px solid var(--el-border-color-light); border-radius:8px; overflow:hidden }
header, .model { padding:10px 14px }
header { background:var(--el-fill-color-light) }
.model + .model { border-top:1px solid var(--el-border-color-lighter) }
</style>
