<template>
  <section v-if="groups.length" class="impact-map" aria-label="告警关联拓扑">
    <div class="meta">
      <span>{{ windowLabel }} · {{ rows.length }} 组调用证据</span>
      <el-button v-if="active.source" link type="primary"
        @click="$router.push({path:'/apm',query:{source:active.source}})">查看当前服务拓扑 →</el-button>
    </div>
    <div class="flow">
      <div class="origin">
        <small><el-icon><Monitor/></el-icon> 告警主机</small>
        <strong>{{ host || '主机未标识' }}</strong>
        <span>{{ groups.length }} 个关联对象</span>
      </div>
      <div class="join">关联</div>
      <div class="apps">
        <button v-for="g in groups" :key="g.id" :aria-pressed="active.id===g.id" @click="selected=g.id">
          <small><el-icon><Connection/></el-icon> {{g.errors?'存在失败记录':'关联应用'}}</small>
          <strong>{{ g.name }}</strong>
          <span>{{ g.calls.length }} 组记录 · {{g.errors}} 次失败</span>
        </button>
      </div>
      <div class="join calls">调用</div>
      <div class="targets">
        <button v-for="(r,i) in active.calls" :key="i" :class="{failed:r.errors>0}" @click="detail=r">
          <div><small>{{labels[r.kind] || '服务'}} · {{r.operation}}</small><strong>{{r.kind==='server'?r.route:r.target}}</strong></div>
          <div class="latency"><b>P95 {{r.p95}} 毫秒</b><span>{{r.errors}} / {{r.n}} 失败</span></div>
        </button>
      </div>
    </div>
    <div class="hint">按告警时间窗展示最多 15 组调用，点击记录查看样本。关联关系不代表故障原因。</div>
    <el-dialog :model-value="!!detail" title="调用样本" width="min(520px,94vw)" append-to-body @close="detail=null">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item v-for="[key,title] in fields" :key="key" :label="title">{{detail[key]??'—'}}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </section>
</template>
<script setup>
import { computed, ref } from 'vue'
import { groupImpact } from '../utils/impact'
const props=defineProps({ evidence:Object,host:String })
const selected=ref(''),detail=ref(null)
const rows=computed(()=>props.evidence?.rows||[])
const groups=computed(()=>groupImpact(rows.value))
const active=computed(()=>groups.value.find(x=>x.id===selected.value)||groups.value[0])
const labels={db:'数据库',http:'外部接口',mq:'消息中间件',server:'应用入口'}
const fields=[['name','应用'],['route','接口'],['target','目标'],['operation','操作'],['n','调用次数'],['errors','失败次数'],['p95','P95 毫秒'],['peak','峰值毫秒'],['sample','样本时间（北京）'],['trace','链路编号']]
const clock=t=>new Date(t*1000).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'})
const windowLabel=computed(()=>props.evidence?.start&&props.evidence?.end?
  clock(props.evidence.start)+' 至 '+clock(props.evidence.end)+'（北京）':'告警时间窗')
</script>
<style scoped>
.meta,.flow,.targets button{display:flex;gap:12px;align-items:center;justify-content:space-between}
.meta{flex-wrap:wrap;font-size:13px;color:var(--el-text-color-regular)}
.flow{background:radial-gradient(var(--el-border-color) 1px,transparent 1px) 0 0/15px 15px;background-color:var(--el-fill-color-lighter);padding:18px;border-radius:10px;gap:0;margin:10px 0}
.origin,button{border:1px solid var(--el-border-color);padding:13px;border-radius:9px;background:var(--el-bg-color);text-align:left;color:inherit;font:inherit;overflow-wrap:anywhere}
.origin{width:20%;border-left:4px solid var(--el-color-warning)}
button{cursor:pointer;width:100%}
button:hover,button[aria-pressed=true]{border-color:var(--el-color-primary);background:var(--el-color-primary-light-9)}
.apps,.targets{max-height:245px;overflow:auto;display:grid;gap:8px;width:24%;min-width:0}
.targets{width:38%}.targets button{padding:10px 14px}.failed{border-left:4px solid var(--el-color-danger)}.failed b{color:var(--el-color-danger)}
small,.hint,.flow span{color:var(--el-text-color-secondary);font-size:12px}
strong{display:block;margin:5px 0;font-size:14px}
.latency{font-size:12px;flex-shrink:0;text-align:right}.latency span{display:block;margin-top:4px}
.join{flex:1;border-bottom:2px dashed var(--el-border-color-darker);font-size:12px;text-align:center;color:var(--el-text-color-secondary);padding-bottom:4px}
.calls{border-bottom-style:solid;border-color:var(--el-color-primary)}
@media(max-width:850px){.flow{flex-direction:column;padding:10px}.flow>*{width:100%}.join{margin:6px 0}.apps{max-height:160px}}
</style>
