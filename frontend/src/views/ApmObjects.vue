<template>
<div class="page-container">
 <div class="page-head"><h2 class="page-title">监控对象</h2><div><el-button @click="load">刷新</el-button><el-button type="primary" @click="edit()">新增对象</el-button></div></div>
 <el-card shadow="never">
  <el-input v-model="search" clearable placeholder="按对象名称或主机搜索" style="max-width:340px;margin-bottom:16px"/>
  <el-table :data="filtered" stripe>
   <el-table-column label="对象" min-width="140"><template #default="{row}"><el-link type="primary" @click="$router.push({path:'/apm',query:{source:row.id}})">{{row.name}}</el-link></template></el-table-column>
   <el-table-column label="采集方式" width="140"><template #default="{row}">{{types[row.kind]}}</template></el-table-column>
   <el-table-column label="关联主机" min-width="150"><template #default="{row}">{{row.alias||row.host||'未关联'}}</template></el-table-column>
   <el-table-column label="状态" width="125"><template #default="{row}"><el-tag :type="status(row)[0]">{{status(row)[1]}}</el-tag></template></el-table-column>
   <el-table-column label="最近一次采集" min-width="180"><template #default="{row}">{{row.last?new Date(row.last*1000).toLocaleString('zh-CN'):'—'}}<div v-if="row.kind==='http'&&row.last">{{row.info.code||'连接失败'}} · {{row.info.ms}} 毫秒</div></template></el-table-column>
   <el-table-column label="操作" width="250"><template #default="{row}">
    <el-button link type="primary" @click="edit(row)">编辑</el-button>
    <template v-if="row.kind!=='local'">
     <el-button link type="primary" @click="save({...row,enabled:!row.enabled})">{{row.enabled?'暂停':'启用'}}</el-button>
     <el-button v-if="row.kind==='http'" :disabled="!row.enabled" link type="primary" @click="test(row)">立即拨测</el-button>
     <el-button v-else link type="primary" @click="guide(row)">接入</el-button>
     <el-popconfirm title="删除配置并撤销接入？历史记录到期清理。" @confirm="remove(row)"><template #reference><el-button link type="danger">删除</el-button></template></el-popconfirm>
    </template>
   </template></el-table-column>
  </el-table>
  <p>绑定主机后，新的告警分析会按主机和时间窗口查找应用调用。暂停接入不会停止目标应用。</p>
 </el-card>
 <el-dialog v-model="visible" :title="form.id?'编辑监控对象':'新增监控对象'" width="min(560px,94vw)">
 <el-form label-width="116px">
  <el-form-item label="对象名称"><el-input v-model.trim="form.name" :disabled="form.kind==='local'" maxlength="60" placeholder="中文、字母、数字、点、短横线或下划线"/></el-form-item>
  <el-form-item label="采集方式"><el-radio-group v-model="form.kind" :disabled="!!form.id"><el-radio-button v-for="k in form.kind==='local'?['local']:['http','otel']" :key="k" :value="k">{{types[k]}}</el-radio-button></el-radio-group></el-form-item>
  <el-form-item label="Zabbix 主机"><el-select v-model="form.host_id" clearable filterable placeholder="选择运行该服务的主机" @change="fill"><el-option v-for="h in hosts" :key="h.host_id" :value="h.host_id" :label="h.name+' · '+h.host+' · '+h.ip"/></el-select></el-form-item>
  <template v-if="form.kind==='http'">
   <el-form-item label="拨测地址"><el-input v-model.trim="form.url" placeholder="主机 IPv4 地址和健康检查路径"/></el-form-item>
   <el-form-item label="期望状态码"><el-input-number v-model="form.expected" :min="200" :max="599"/></el-form-item>
   <el-form-item label="间隔（秒）"><el-input-number v-model="form.interval" :min="30" :max="3600"/></el-form-item>
   <el-form-item label="超时（秒）"><el-input-number v-model="form.timeout" :min="1" :max="15"/></el-form-item>
   <el-alert title="仅使用安全的只读 GET 健康接口。校验 HTTPS 证书，不跟随跳转，不支持查询参数。" :closable="false"/>
  </template>
  <el-alert v-if="form.kind==='otel'" title="保存后生成一次性展示的接入密钥。支持标准 OTLP 链路上报。" :closable="false"/>
 </el-form>
 <template #footer><el-button @click="visible=false">取消</el-button><el-button type="primary" :loading="busy" @click="save(form)">保存</el-button></template>
 </el-dialog>
 <el-dialog v-model="help" title="应用链路接入" @closed="key=''">
 <p>在应用服务器安装对应语言的 OpenTelemetry 探针。通过安全渠道取得接收端的公开证书，保存为 /etc/otel/myops.crt。密钥只在创建或重置时显示，不要提交到代码仓库。</p>
 <el-radio-group v-model="grpc"><el-radio-button :value="false">HTTP 二进制</el-radio-button><el-radio-button :value="true">gRPC</el-radio-button></el-radio-group>
 <pre>{{example}}</pre>
 <el-alert title="只接收链路。请勿使用未加密的管理连接传递密钥。更换密钥后须同步更新应用。" type="warning" :closable="false"/>
 <template #footer><el-popconfirm title="现有密钥将立即失效，确认重置？" @confirm="rotate"><template #reference><el-button>重置密钥</el-button></template></el-popconfirm><el-button type="primary" @click="help=false">完成</el-button></template>
 </el-dialog>
</div>
</template>
<script setup>
import {ref,computed,onMounted} from 'vue'
import api from '../utils/api'
import {ElMessage} from 'element-plus'
const types={local:'内置应用',http:'HTTP 拨测',otel:'链路上报'}
const items=ref([]),hosts=ref([]),search=ref(''),form=ref({}),visible=ref(false),busy=ref(false),help=ref(false),key=ref(''),selected=ref({}),grpc=ref(false)
const filtered=computed(()=>items.value.filter(o=>[o.name,o.alias,o.host,o.ip].join(' ').toLowerCase().includes(search.value.toLowerCase())))
function status(o){
 if(!o.enabled)return ['info','已暂停']
 if(o.kind==='local')return ['success','内置采集']
 if(!o.last)return ['info','等待数据']
 if(Date.now()/1000-o.last>(o.kind==='http'?o.interval*2+20:600))return ['warning','暂无新数据']
 return o.info.failed?['danger','拨测异常']:['success',o.kind==='http'?'正常':'已收到']
}
const example=computed(()=>['OTEL_SERVICE_NAME='+selected.value.name,'OTEL_TRACES_EXPORTER=otlp','OTEL_METRICS_EXPORTER=none','OTEL_LOGS_EXPORTER=none','OTEL_EXPORTER_OTLP_PROTOCOL='+(grpc.value?'grpc':'http/protobuf'),'OTEL_EXPORTER_OTLP_ENDPOINT=https://'+location.hostname+':'+(grpc.value?4317:4318),'OTEL_EXPORTER_OTLP_CERTIFICATE=/etc/otel/myops.crt','OTEL_EXPORTER_OTLP_HEADERS=x-myops-key='+(key.value||'请使用已保存的密钥')].join('\n'))
async function load(){items.value=(await api.get('/apm/manage')).data}
async function edit(row){form.value=row?{...row}:{kind:'http',interval:60,timeout:5,expected:200,name:'',host_id:'',url:''};visible.value=true;hosts.value=(await api.get('/zabbix/hosts',{params:{limit:500}})).data}
function fill(id){if(form.value.kind==='http')form.value.url='http://'+(hosts.value.find(h=>h.host_id===id)?.ip||'')+'/'}
function guide(o,k=''){selected.value=o;key.value=k;help.value=true}
async function rotate(){key.value=(await api.post('/apm/objects/'+selected.value.id+'/rotate')).data.key}
async function save(o){if(!o.name)return ElMessage.warning('请填写对象名称')
 busy.value=true
 try{const {data}=await api.put('/apm/objects/'+(o.id||'new'),{...o,host_id:o.host_id||''});visible.value=false;if(data.key)guide({...o,id:data.id},data.key);await load()}
 finally{busy.value=false}}
async function remove(o){await api.delete('/apm/objects/'+o.id);await load()}
async function test(o){const {data}=await api.post('/apm/objects/'+o.id+'/test');ElMessage[data.failed?'warning':'success']('拨测结果：'+(data.code||'连接失败')+'，'+data.ms+' 毫秒');await load()}
onMounted(load)
</script>
<style scoped>p{font-size:13px;color:var(--el-text-color-secondary);line-height:1.8}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--el-fill-color-light);padding:14px;border-radius:8px}</style>
