<template>
  <el-card shadow="never" class="intel-card">
    <div class="intel-head">
      <strong><el-icon><Lock/></el-icon> 安全情报</strong>
      <small>CISA KEV</small>
      <span class="metric">今日新增 <b>{{stats.new||0}}</b></span>
      <span class="metric">近期相关待核查 <b>{{stats.pending||0}}</b></span>
      <span class="metric">处理中 <b>{{stats.doing||0}}</b></span>
      <span class="spacer"/>
      <small v-if="info.success">上次成功 {{time(info.success)}} · {{info.source}}</small>
      <el-button v-if="compact" link type="primary" @click="$router.push('/intel')">查看全部 →</el-button>
      <template v-else>
        <el-button @click="load" :loading="loading">刷新</el-button>
        <el-button v-if="auth.isAdmin" :loading="syncing" @click="sync">立即同步</el-button>
        <el-button v-if="auth.isAdmin" @click="draft={...config};settings=true">配置</el-button>
      </template>
    </div>
    <el-alert v-if="error || info.failed || !config.enabled || stale" :closable="false" show-icon type="warning"
      :title="error || (info.failed?'同步失败，保留上次成功数据，自动同步开启时将在 15 分钟后重试':!config.enabled?'自动同步已暂停':'同步超时，以下为历史缓存')"/>
    <div v-if="!compact" class="filters">
      <el-radio-group v-model="scope" @change="search">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button value="focus">晨检重点</el-radio-button>
        <el-radio-button value="new">今日新增</el-radio-button>
        <el-radio-button value="related" v-if="config.relevance">相关产品</el-radio-button>
      </el-radio-group>
      <el-input v-model="keyword" clearable placeholder="搜索 CVE、厂商、产品或标题" style="width:272px" @clear="search" @keyup.enter="search"/>
      <el-select v-model="state" placeholder="我的处理状态" clearable style="width:156px" @change="search">
        <el-option v-for="(label,key) in states" :key="key" :value="key" :label="label"/>
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
    </div>
    <el-table :data="rows" v-loading="loading" @row-click="show" row-class-name="notice-row" size="small"
              :empty-text="error?'读取失败，请重试':!info.success?'等待首次同步':compact?'近 30 天暂无未处理的重点情报':'没有符合条件的记录'">
      <el-table-column label="优先级" width="86">
        <template #default="{row}"><el-tag size="small" :type="colors[row.priority]">{{levels[row.priority]}}</el-tag></template>
      </el-table-column>
      <el-table-column label="风险与产品" min-width="260">
        <template #default="{row}">
          <div class="headline">{{row.zh?.title || row.vulnerabilityName}}</div>
          <small>{{row.cve}} · {{row.product}} <b v-if="row.ransom" class="ransom">勒索活动相关</b></small>
        </template>
      </el-table-column>
      <el-table-column v-if="config.relevance" label="同类资产" width="114">
        <template #default="{row}">{{row.related?row.related+' 项待比对':'未匹配'}}</template>
      </el-table-column>
      <el-table-column label="下一步" min-width="150"><template #default="{row}">
        <span class="next">{{next(row)}}</span>
      </template></el-table-column>
      <el-table-column prop="dateAdded" label="收录日期" width="110"/>
      <el-table-column label="我的状态" width="96"><template #default="{row}"><el-button link type="primary" @click.stop="show(row)">{{states[row.state]}} ›</el-button></template></el-table-column>
    </el-table>
    <div class="foot">
      <small>仅收录已有实际利用证据的漏洞。{{config.relevance?'同类资产按可见产品统计，实际影响需核实版本和补丁。':''}}</small>
      <el-pagination v-if="!compact" small background layout="total,prev,pager,next" :page-size="20" :total="total" v-model:current-page="page" @current-change="load"/>
    </div>
    <el-drawer v-model="opened" title="安全情报详情" size="min(640px,96vw)" append-to-body>
      <div v-if="item" class="intel-detail">
        <el-tag :type="colors[item.priority]">{{levels[item.priority]}}</el-tag> {{item.cve}} · {{item.dateAdded}} 收录
        <h2>{{item.zh?.title||item.vulnerabilityName}}</h2>
        <p>{{item.vendorProject}} · {{item.product}}</p>
        <el-alert v-if="item.ransom" title="CISA 已记录该漏洞被用于勒索活动" type="warning" :closable="false"/>
        <h4>风险摘要 <small>{{item.zh?'AI 译文，关键操作请核对原文':'CISA 原文'}}</small></h4>
        <p>{{item.zh?.summary||item.shortDescription}}</p>
        <h4>处置建议</h4><p>{{item.zh?.action||item.requiredAction}}</p>
        <p v-if="config.relevance">{{item.related?item.family+' 类可见资产 '+item.related+' 项，需比对厂商公告和补丁记录。':'未匹配到可见产品，仍需确认资产资料是否完整。'}}</p>
        <el-collapse v-if="item.zh"><el-collapse-item title="核对英文原文"><b>{{item.vulnerabilityName}}</b><p>{{item.shortDescription}}</p>{{item.requiredAction}}</el-collapse-item></el-collapse>
        <p><a :href="'https://www.cisa.gov/known-exploited-vulnerabilities-catalog?search_api_fulltext='+item.cve" target="_blank" rel="noopener noreferrer">查看 CISA 官方记录 ↗</a></p>
        <h4>我的处理记录</h4>
        <el-radio-group v-model="decision.state" size="small">
          <el-radio-button v-for="(label,key) in states" :key="key" :value="key">{{label}}</el-radio-button>
        </el-radio-group>
        <el-input type="textarea" v-model="decision.note" :rows="3" placeholder="核查结论、变更单号或后续安排（仅自己可见）" maxlength="500" show-word-limit style="margin:16px 0"/>
        <el-button type="primary" :loading="saving" @click="save">保存处理记录</el-button>
        <small v-if="item.reviewed"> 更新于 {{time(item.reviewed)}}</small>
      </div>
    </el-drawer>
    <el-dialog v-model="settings" title="安全情报配置" width="min(500px,94vw)" append-to-body>
      <el-form label-width="124px">
        <el-form-item label="情报源">CISA KEV · 官方 GitHub 镜像备用</el-form-item>
        <el-form-item label="自动同步"><el-switch v-model="draft.enabled"/></el-form-item>
        <el-form-item label="同步间隔"><el-input-number v-model="draft.hours" :min="1" :max="24" :precision="0"/> 小时</el-form-item>
        <el-form-item label="AI 中文摘要"><el-switch v-model="draft.translate"/>　已缓存 {{stats.translated||0}} 篇</el-form-item>
        <el-form-item label="CMDB 产品关联"><el-switch v-model="draft.relevance"/></el-form-item>
      </el-form>
      <p>首次导入保留历史，按北京时间统计新增。仅发送公开通告给已配置的 AI 服务，不发送资产数据。飞书推送关闭。</p>
      <template #footer><el-button type="primary" @click="configure" :loading="saving">保存配置</el-button></template>
    </el-dialog>
  </el-card>
</template>
<script setup>
import {ref,computed,onMounted,onBeforeUnmount} from 'vue'
import {Lock} from '@element-plus/icons-vue'
import {ElMessage} from 'element-plus'
import api from '../utils/api'
import {useAuthStore} from '../stores/auth'
const props=defineProps({compact:Boolean})
const auth=useAuthStore()
const levels=['关注','优先','紧急'], colors=['info','warning','danger']
const states={pending:'待核查',doing:'处理中',done:'已处理',safe:'不受影响',watch:'持续关注'}
const rows=ref([]),page=ref(1),total=ref(0),keyword=ref(''),scope=ref(props.compact?'focus':''),state=ref('')
const stats=ref({}),info=ref({}),config=ref({enabled:true}),draft=ref({}),settings=ref(false)
const loading=ref(false),syncing=ref(false),saving=ref(false),error=ref(''),item=ref(),opened=ref(false),decision=ref({})
const time=s=>new Date(s).toLocaleString('zh-CN',{hour12:false})
const stale=computed(()=>info.value.success && Date.now()-Date.parse(info.value.success)>(config.value.hours*60+15)*60000)
function next(r){
  if(r.state==='done'||r.state==='safe')return '已记录结论'
  if(r.state==='doing')return '跟进处置进度'
  if(r.state==='watch')return '复查厂商更新'
  return r.related?'比对版本和补丁':'确认是否使用该产品'
}
let seq=0,timer
async function load(){
  const id=++seq
  loading.value=true
  try{
    const {data}=await api.get('/intel',{params:{scope:scope.value,state:state.value,keyword:keyword.value,page:page.value,size:props.compact?5:20}})
    if(id!==seq)return
    rows.value=data.items;total.value=data.total;stats.value=data.summary;info.value=data.info;config.value=data.config
    error.value=''
  }catch{error.value='安全情报读取失败，请稍后刷新'}
  finally{if(id===seq)loading.value=false}
}
function search(){page.value=1;load()}
function show(row){item.value=row;decision.value={state:row.state,note:row.note};opened.value=true}
async function save(){
  saving.value=true
  try{
    await api.put('/intel/'+item.value.cve+'/review',decision.value)
    opened.value=false;ElMessage.success('已保存');await load()
  }catch{ElMessage.error('未能保存处理记录')}
  finally{saving.value=false}
}
async function configure(){
  saving.value=true
  try{
    await api.put('/intel/config',draft.value,{timeout:75000})
    settings.value=false;ElMessage.success('配置已保存');if(!draft.value.relevance && scope.value==='related')scope.value=''
    search()
  }catch{ElMessage.error('配置保存失败')}
  finally{saving.value=false}
}
async function sync(){
  syncing.value=true
  try{
    const {data}=await api.post('/intel/sync',null,{timeout:75000})
    if(data.ok)ElMessage.success('同步完成')
    else ElMessage.warning('暂时无法连接情报源')
  }catch{ElMessage.error('同步未完成，请稍后刷新')}
  finally{syncing.value=false;load()}
}
onMounted(()=>{load();timer=setInterval(()=>{if(!document.hidden&&!loading.value&&!opened.value&&!settings.value)load()},300000)})
onBeforeUnmount(()=>clearInterval(timer))
</script>
<style scoped>
.intel-card{margin-top:14px}
.intel-head,.filters,.foot{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.intel-head,.filters{margin-bottom:14px}
.intel-head strong{display:flex;align-items:center;gap:7px;font-size:16px}
.intel-head .el-icon,.metric b,.intel-detail a{color:var(--el-color-primary)}
.metric{font-size:13px}
.spacer{flex:1}
small{color:var(--el-text-color-secondary);font-size:12px}
.foot{justify-content:space-between;margin-top:12px}
.headline{font-size:14px;font-weight:500;color:var(--el-text-color-primary);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ransom{color:var(--el-color-danger);font-weight:500}
.intel-card :deep(.notice-row){cursor:pointer}
.intel-detail{line-height:1.65;overflow-wrap:anywhere}
.intel-detail h2{line-height:1.4;font-size:21px}
.intel-detail h4{margin-bottom:4px}
.intel-detail p{margin:6px 0 16px}
</style>
