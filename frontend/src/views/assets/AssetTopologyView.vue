<template>
  <div class="page-container">
    <h2 class="page-title">资产拓扑</h2>
    <el-card shadow="never">
      <div class="toolbar">
        <el-select v-model="rootId" filterable remote :remote-method="search" placeholder="按名称或 IP 选择根节点" style="width:310px" @change="load">
          <el-option v-for="o in options" :key="o.id" :label="o.name+' · '+o.type_name+' #'+o.id" :value="o.id"/>
        </el-select>
        <el-radio-group v-model="direction">
          <el-radio-button value="both">双向</el-radio-button>
          <el-radio-button value="in">上游</el-radio-button>
          <el-radio-button value="out">下游</el-radio-button>
        </el-radio-group>
        <el-button :disabled="!rootId" @click="load(rootId)">刷新</el-button>
        <RelationTypes @loaded="updateLabels"/>
      </div>
      <div v-loading="loading" class="stage">
        <el-empty v-if="!root" description="选择根节点，逐层展开上下游关系"/>
        <template v-else>
          <div class="actions">
            <el-button v-if="history.length" link @click="load(history.at(-1),history.slice(0,-1))">← 返回上一根节点</el-button>
            <router-link :to="{path:'/assets',query:{ci:root.id}}">查看 {{root.name}} 详情 ↗</router-link>
          </div>
          <RelationMap :asset="root" :labels="labels" :types="types" :direction="direction" @visit="visit"/>
          <el-table :data="edges" size="small" max-height="260">
            <el-table-column prop="src_name" label="源资产" min-width="160"/>
            <el-table-column label="关系"><template #default="{row}">{{labels[row.relation_type]||row.relation_type}}</template></el-table-column>
            <el-table-column prop="dst_name" label="目标资产" min-width="160"/>
            <el-table-column width="110"><template #default="{row}"><el-button link type="primary" @click="load(row.src_id===root.id?row.dst_id:row.src_id,[...history,root.id])">设为根节点</el-button></template></el-table-column>
          </el-table>
        </template>
      </div>
    </el-card>
  </div>
</template>
<script setup>
import {ref,computed,onMounted} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {ElMessage} from 'element-plus'
import RelationTypes from './RelationTypes.vue'
import RelationMap from './RelationMap.vue'
import {visibleRelation} from './assetGraph'
import api from '../../utils/api'
const route=useRoute(),router=useRouter()
const root=ref(),rootId=ref(),types=ref({}),results=ref([]),history=ref([]),loading=ref(false),direction=ref('both')
const builtins={runs_on:'运行于',depends_on:'依赖',contains:'包含',same_asset:'同一资产',connected_to:'连接到'}
const labels=ref(builtins)
function updateLabels(rows){labels.value={...builtins,...Object.fromEntries(rows.map(r=>[r.code,r.name]))}}
const edges=computed(()=>root.value.relations.filter(r=>visibleRelation(r,labels.value) && (direction.value==='both'|| (direction.value==='out'?r.src_id:r.dst_id)===root.value.id)))
const options=computed(()=>root.value&&!results.value.some(x=>x.id===root.value.id)?[root.value,...results.value]:results.value)
function visit(item){router.push({path:'/assets',query:{ci:item.id}})}
let query=0,request=0
async function search(keyword=''){
  const n=++query
  const {data}=await api.get('/assets/instances',{params:{keyword,page_size:50}})
  if(query===n)results.value=data.items
}
async function load(id,trail=[]){
  const n=++request
  loading.value=true
  try{
    const {data}=await api.get('/assets/instances/'+id)
    if(request!==n)return
    root.value=data
    rootId.value=id
    history.value=trail
  }catch{
    if(request===n){rootId.value=root.value?.id;ElMessage.error('无法读取该资产')}
  }finally{if(n===request)loading.value=false}
}
onMounted(async()=>{
  types.value=Object.fromEntries((await api.get('/assets/types')).data.map(t=>[t.code,t.name]))
  search()
  const id=Number(route.query.root||route.query.ci)
  if(id)load(id)
})
</script>
<style scoped>
.toolbar,.actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.actions{margin-top:12px;font-size:13px}
.actions a{color:var(--el-color-primary)}
.stage{--graph-height:62vh;--graph-min:360px;min-height:350px}
</style>
