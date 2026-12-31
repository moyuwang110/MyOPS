<template>
  <div class="page-container">
    <h2 class="page-title">{{ titles[kind] }} <el-tag>仅授权主机</el-tag></h2>
    <el-card shadow="never" v-loading="busy">
      <div class="tools">
        <el-select v-model="host" filterable :clearable="kind!=='apm'" :placeholder="kind==='apm'?'请选择主机':'全部授权主机'" style="width:300px" @change="load(1)">
          <el-option v-for="h in hosts" :key="h.id" :value="h.id" :label="h.name"/>
        </el-select>
        <el-button @click="load(page)">刷新</el-button>
        <span>{{hosts.length}} 台授权主机</span>
      </div>
      <p>{{ hints[kind] }}</p>
      <el-alert v-if="failed" type="error" title="读取失败，请刷新权限或检查数据源" :closable="false"/>
      <el-table v-else :data="rows" stripe :empty-text="reason||'当前范围暂无数据'">
        <el-table-column v-if="kind==='reports'" type="expand">
          <template #default="{row}"><pre>{{row.report}}</pre></template>
        </el-table-column>
        <el-table-column v-for="[key,label] in columns[kind]" :key="key" :label="label" :min-width="key==='title'?230:110">
          <template #default="{row}">{{display(key,row[key])}}</template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="total>20" :total="total" :page-size="20" :current-page="page" layout="prev,pager,next" @current-change="load"/>
    </el-card>
  </div>
</template>
<script setup>
import {ref,onMounted} from 'vue'
import api from '../utils/api'
const props=defineProps({kind:String})
const titles={reports:'AI 分析报告',output:'报表中心',apm:'应用性能与服务拓扑',vms:'虚拟化监控'}
const hints={reports:'展开告警查看分析结果。',output:'按主机、等级和状态汇总已同步的历史告警。',apm:'选择主机查看近一小时绑定服务及指向本机的调用摘要。',vms:'仅展示与授权主机 IP 精确匹配的唯一虚拟机。'}
const columns={
  reports:[['name','主机'],['title','告警'],['severity','等级'],['time','发生时间']],
  output:[['name','主机'],['severity','等级'],['status','状态'],['count','告警数']],
  apm:[['name','关联服务'],['kind','类型'],['operation','操作'],['n','调用次数'],['errors','错误数'],['p95','P95 (ms)']],
  vms:[['name','虚拟机'],['guest_ip','IP 地址'],['power_state','电源状态'],['guest_os','系统']]
}
function display(k,v){
  if(k==='time'&&v)return new Date(/Z|[+-]\d\d:\d\d$/.test(v)?v:v+'Z').toLocaleString()
  if(k==='status')return v==='problem'?'未恢复':v==='resolved'?'已恢复':v
  return v??'—'
}
const busy=ref(false),failed=ref(false),host=ref(''),hosts=ref([]),rows=ref([]),reason=ref(''),page=ref(1),total=ref(0)
let seq=0
async function load(n){
  const id=++seq
  busy.value=true;failed.value=false;rows.value=[];total.value=0
  try{
    const {data}=await api.get('/resources/pages/'+props.kind,{params:{host:host.value||'',page:n}})
    if(id!==seq)return
    hosts.value=data.hosts;rows.value=data.rows;page.value=n;total.value=data.total||0
    reason.value=data.reason||(props.kind==='apm'&&!host.value&&hosts.value.length?'请先选择授权主机':'')
  }catch{
    if(id===seq){failed.value=true;hosts.value=[];host.value=''}
  }finally{if(id===seq)busy.value=false}
}
onMounted(()=>load(1))
</script>
<style scoped>
.tools{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
span,p{font-size:13px;color:var(--el-text-color-secondary)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:12px 24px;font:inherit;line-height:1.8}
</style>
