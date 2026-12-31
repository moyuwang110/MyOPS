<template>
  <div class="page-container">
    <h2 class="page-title">资产台账</h2>

    <el-empty v-if="loaded && !types.length" :description="auth.isAdmin ? '暂无资产模型' : '暂无已授权的资产模型，请联系管理员'" />
    <div v-else v-loading="!loaded" class="asset-workspace">
      <aside aria-label="资产模型">
        <el-input v-model="menuTerm" :prefix-icon="Search" placeholder="搜索分组或模型" clearable/>
        <section v-for="group in groups" :key="group.id">
          <button class="group" :aria-expanded="!!menuTerm || !folded[group.id]"
                  @click="folded[group.id]=!folded[group.id]" :disabled="!!menuTerm">
            <el-icon><ArrowDown v-if="menuTerm || !folded[group.id]"/><ArrowUp v-else/></el-icon>
            {{ group.name }} <small>{{ group.models.length }} 类</small>
          </button>
          <template v-if="menuTerm || !folded[group.id]">
            <button v-for="t in group.models" :key="t.id" class="model" :class="{current:activeType===t.code}"
                    :aria-current="activeType===t.code ? 'page' : undefined" @click="choose(t.code)">
              <span>{{ t.name }}</span><em v-if="!canWrite(t.code)">只读</em><small>{{ t.instance_count || 0 }}</small>
            </button>
          </template>
        </section>
        <el-empty v-if="!groups.length && loaded" :image-size="54" description="没有匹配的模型"/>
      </aside>
      <el-card v-if="activeType" shadow="never">
      <div class="toolbar heading">
        <strong>{{ types.find(t=>t.code===activeType)?.name || '资产台账' }}</strong>
        <span class="text-muted">{{ total }} 项</span>
        <span class="flex-grow" />
        <el-button :icon="Setting" @click="colSettingVisible = true">列设置</el-button>
        <el-dropdown @command="doExport">
          <el-button :icon="Download" :loading="exporting">
            导出<el-icon class="el-icon--right"><ArrowDown /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="csv">导出 CSV</el-dropdown-item>
              <el-dropdown-item command="xlsx">导出 Excel</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button :icon="Upload" :loading="importing" v-if="activeType && activeWritable" @click="triggerImport">导入</el-button>
        <input ref="fileInput" type="file" accept=".csv,.xlsx,.xlsm"
               style="display: none" @change="doImport" />
        <el-button :icon="Refresh" :loading="syncing" v-if="auth.isAdmin" @click="doSync">立即同步</el-button>
        <el-button type="primary" :icon="Plus" v-if="activeWritable" @click="openCreate">新建资产</el-button>
      </div>

      <div class="toolbar">
        <el-input v-model="keyword" placeholder="名称 / IP / 业务系统 / 责任人" clearable
                  style="width: 260px" :prefix-icon="Search" @keyup.enter="query" />
        <el-input v-show="extra" v-model="cidrFilter" placeholder="网段 CIDR" clearable
                  style="width: 170px" @keyup.enter="query" @clear="query">
          <template #prefix><el-icon><Connection /></el-icon></template>
        </el-input>
        <el-select v-model="statusFilter" placeholder="状态" clearable style="width: 130px" @change="query">
          <el-option v-for="(label, key) in statusLabels" :key="key" :label="label" :value="key" />
        </el-select>
        <el-select v-model="envFilter" placeholder="环境" clearable style="width: 130px" @change="query">
          <el-option v-for="(label, key) in envLabels" :key="key" :label="label" :value="key" />
        </el-select>
        <el-select v-show="extra" v-model="ownerFilter" placeholder="责任人" clearable style="width: 140px" @change="query">
          <el-option v-for="o in ownerOptions" :key="o" :label="o" :value="o" />
        </el-select>
        <el-input v-show="extra" v-model="business" placeholder="业务系统（精确）" clearable style="width:160px" @keyup.enter="query" @clear="query" />
        <el-input v-show="extra" v-model="tag" placeholder="标签" clearable style="width:130px" @keyup.enter="query" @clear="query" />
        <el-button type="primary" :icon="Search" :loading="loading" @click="query">查询</el-button>
        <el-button link type="primary" @click="extra=!extra">{{ extra ? '收起筛选' : '更多筛选' }}{{ extraCount ? ' ('+extraCount+')' : '' }}</el-button>
      </div>
      <ResourceActions :scope="filterScope" :filters="{keyword,cidrFilter,statusFilter,envFilter,ownerFilter,business,tag}"
                       :selected="selected" :statuses="statusLabels" :environments="envLabels"
                       @apply="applyFilters" @refresh="refreshAssets" />
      <el-dialog v-model="showErrors" title="导入结果" width="min(620px,94vw)">
        <p>{{ importSummary }} · 显示前 {{ importErrors.length }} 条错误</p>
        <el-scrollbar max-height="360px">
          <p v-for="(error,i) in importErrors" :key="i">{{ error }}</p>
        </el-scrollbar>
      </el-dialog>
      <el-table ref="assetTable" :data="items" @selection-change="selected=$event" v-loading="loading" stripe border
                style="width: 100%; margin-top: 14px" @sort-change="onSortChange">
        <el-table-column v-if="activeWritable" :selectable="row=>canWrite(row.type_code)" type="selection" width="46" fixed="left" />
        <el-table-column v-for="col in visibleColumns" :key="col.key" :prop="col.key"
                         :label="col.label" :width="col.width" :min-width="col.minWidth"
                         :align="col.align || 'left'" :sortable="col.sortable ? 'custom' : false"
                         show-overflow-tooltip>
          <template #default="{ row }">
            <el-link v-if="col.key === 'name'" type="primary" @click="openDetail(row)">
              {{ row.name || row.identity_key }}
            </el-link>
            <el-tag v-else-if="col.key === 'type_name'" size="small" effect="plain">
              {{ row.type_name || row.type_code }}
            </el-tag>
            <el-tag v-else-if="col.key === 'status'" :type="statusTag(row.status)" size="small">
              {{ statusLabels[row.status] || row.status }}
            </el-tag>
            <el-tag v-else-if="col.key === 'environment'" :type="envTag(row.environment)"
                    size="small" effect="plain">{{ envLabel(row.environment) }}</el-tag>
            <el-tag v-else-if="col.key === 'source'" :type="sourceTag(row.source)"
                    size="small" effect="plain">{{ sourceLabel(row.source) }}</el-tag>
            <SpecTags v-else-if="col.key === 'open_ports'" compact :value="portsText(row)"/>
            <SpecTags v-else-if="col.attr && ['vdisk','firewallPort'].includes(spec(row.type_code,col.attrName))"
                      compact :disk="col.attrName==='vdisk'" :value="row.attributes?.[col.attrName]"/>
            <span v-else-if="col.attr && spec(row.type_code,col.attrName)==='ram_size'">{{capacity(row.attributes?.ram_size)||'-'}}</span>
            <span v-else-if="col.attr" :class="{ mono: isIpAttr(col.attrName) }">
              {{ formatAttr(row.attributes?.[col.attrName]) }}
            </span>
            <span v-else>{{ row[col.key] || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="activeWritable ? 154 : 82" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">详情</el-button>
            <el-button link type="primary" size="small" v-if="canWrite(row.type_code)" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" size="small" v-if="canWrite(row.type_code)" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无符合条件的资产" />
        </template>
      </el-table>

      <el-pagination class="pager" background layout="total, sizes, prev, pager, next"
                     :total="total" v-model:current-page="page" v-model:page-size="pageSize"
                     :page-sizes="[20, 50, 100, 200]" @current-change="load" @size-change="load" />
    </el-card>
    </div>

    <!-- 列设置 -->
    <el-dialog v-model="colSettingVisible" title="列设置" width="460px">
      <p class="text-muted" style="margin-top: 0">
        勾选显示列，用箭头调整顺序；设置按资产类型分别保存在本地。
      </p>
      <div v-for="(c, i) in columnConfig" :key="c.key" class="col-row">
        <el-checkbox v-model="c.visible" @change="saveColumnConfig">{{ c.label }}</el-checkbox>
        <span class="flex-grow" />
        <el-button-group>
          <el-button size="small" :icon="ArrowUp" :disabled="i === 0" @click="moveColumn(i, -1)" />
          <el-button size="small" :icon="ArrowDown" :disabled="i === columnConfig.length - 1"
                     @click="moveColumn(i, 1)" />
        </el-button-group>
      </div>
      <template #footer>
        <el-button type="primary" @click="colSettingVisible = false">完成</el-button>
      </template>
    </el-dialog>

    <!-- 详情抽屉 -->
    <el-drawer style="transition-property: transform, opacity" v-model="drawerVisible" @closed="trail=[];detail=null;detailRequest++;detailLoading=false" :title="detail?.name || '资产详情'" :size="'min('+detailWidth+'px, 96vw)'">
      <WidthGrip panel="detail" label="调整资产详情宽度" :user="auth.username" @resize="detailWidth=$event"/>
      <div v-if="detail" v-loading="detailLoading">
        <div class="detail-bar">
          <el-button v-if="trail.length" link type="primary" @click="goBack">← 返回上一级</el-button>
          <strong>关联关系</strong>
          <router-link :to="{path:'/assets/topology',query:{root:detail.id}}">打开完整拓扑 ↗</router-link>
        </div>
        <RelationMap :asset="detail" :types="typeNames" :labels="relLabels" @visit="visit"/>
        <el-tabs v-model="detailTab">
        <el-tab-pane label="基本信息" name="info">
        <AssetLinks :asset="detail" />
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="类型">{{ detail.type_name }}</el-descriptions-item>
          <el-descriptions-item label="身份标识">
            <span class="mono">{{ detail.identity_key }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusTag(detail.status)" size="small">{{ statusLabels[detail.status] }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="来源">{{ sourceLabel(detail.source) }}</el-descriptions-item>
          <el-descriptions-item label="责任人">{{ detail.owner || '-' }}</el-descriptions-item>
          <el-descriptions-item label="业务系统">{{ detail.business_system || '-' }}</el-descriptions-item>
          <el-descriptions-item label="环境">{{ envLabel(detail.environment) }}</el-descriptions-item>
          <el-descriptions-item label="最近同步">
            {{ detail.last_synced_at ? fmtTime(detail.last_synced_at) : '-' }}
          </el-descriptions-item>
        </el-descriptions>

        <h4 class="sec-title">属性</h4>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-for="(v, k) in detail.attributes" :key="k" :label="detail.attr_labels?.[k] || k">
            <SpecTags v-if="['vdisk','firewallPort'].includes(spec(detail.type_code,k))" :disk="k==='vdisk'" :value="v"/>
            <span v-else-if="spec(detail.type_code,k)==='ram_size'">{{capacity(v)||'-'}}</span>
            <span v-else>{{ formatAttr(v) }}</span>
          </el-descriptions-item>
        </el-descriptions>

        <template v-if="detail.open_ports && detail.open_ports.length">
          <h4 class="sec-title">防火墙开放端口</h4>
          <el-table :data="detail.open_ports" size="small" border>
            <el-table-column prop="public_ip" label="公网 IP" width="130" />
            <el-table-column label="公网端口" width="116" align="center">
              <template #default="{row}"><SpecTags :value="row.public_port"/></template>
            </el-table-column>
            <el-table-column prop="private_ip" label="内网 IP" width="130" />
            <el-table-column label="内网端口" width="116" align="center">
              <template #default="{row}"><SpecTags :value="row.private_port"/></template>
            </el-table-column>
            <el-table-column prop="remark" label="备注" min-width="140" show-overflow-tooltip />
          </el-table>
        </template>

        </el-tab-pane>
        <el-tab-pane :label="'关系列表 · '+detail.relations.length" name="relations">
        <h4 class="sec-title">
          关系
          <el-button link type="primary" size="small" v-if="canWrite(detail.type_code)" @click="openRelationCreate">新增关系</el-button>
        </h4>
        <el-table :data="detail.relations || []" size="small" border>
          <el-table-column label="源资产" min-width="140"><template #default="{row}">
            <el-link :disabled="row.src_id===detail.id" @click="visit({id:row.src_id})">{{row.src_name}}</el-link>
          </template></el-table-column>
          <el-table-column label="关系" width="130">
            <template #default="{ row }">{{ relLabels[row.relation_type] || row.relation_type }}</template>
          </el-table-column>
          <el-table-column label="目标资产" min-width="140"><template #default="{row}">
            <el-link :disabled="row.dst_id===detail.id" @click="visit({id:row.dst_id})">{{row.dst_name}}</el-link>
          </template></el-table-column>
          <el-table-column label="来源" width="100" align="center">
            <template #default="{ row }">
              <el-tag :type="row.source === 'inferred' ? 'warning' : 'success'" size="small" effect="plain">
                {{ row.source === 'inferred' ? '推断' : '人工' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button v-if="canRelate(row) && row.source === 'inferred'" link type="primary" size="small"
                         @click="adopt(row)">采纳</el-button>
              <el-button link type="danger" size="small" v-if="canRelate(row)" @click="removeRelation(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #empty><span class="text-muted">暂无关系</span></template>
        </el-table>

        </el-tab-pane>
        <el-tab-pane label="最近变更" name="changes">
        <el-timeline>
          <el-timeline-item v-for="c in detail.changes" :key="c.id" :timestamp="fmtTime(c.created_at)">
            <span class="mono">{{ c.action }}</span>
            <span v-if="c.field"> {{ c.field }}：{{ c.old_value || '-' }} → {{ c.new_value || '-' }}</span>
            <span v-else> {{ c.detail }}</span>
            <span class="text-muted"> · {{ c.operator }}</span>
          </el-timeline-item>
        </el-timeline>
        </el-tab-pane>
        </el-tabs>
      </div>
    </el-drawer>

    <!-- 新建 / 编辑弹窗 -->
    <el-dialog v-model="formVisible" :title="form.id ? '编辑资产' : '新建资产'" width="min(670px,96vw)">
      <el-form :model="form" label-width="110px" size="small">
        <el-form-item label="类型" required>
          <el-select v-model="form.type_code" @change="form.attributes={}" :disabled="!!form.id" style="width: 100%">
            <el-option v-for="t in writableTypes" :key="t.code" :label="t.name" :value="t.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="展示名称" />
        </el-form-item>
        <el-form-item label="身份标识">
          <el-input v-model="form.identity_key" :disabled="!!form.id"
                    placeholder="同类型内唯一，留空则取名称" />
        </el-form-item>
        <el-form-item label="责任人">
          <el-input v-model="form.owner" />
        </el-form-item>
        <el-form-item label="业务系统">
          <el-input v-model="form.business_system" />
        </el-form-item>
        <el-form-item label="环境">
          <el-select v-model="form.environment" clearable style="width: 100%">
            <el-option label="运行环境" value="prod" />
            <el-option label="预发" value="staging" />
            <el-option label="测试" value="dev" />
            <el-option label="办公环境" value="office" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width: 100%">
            <el-option v-for="(label, key) in statusLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <template v-if="editableAttrs.length">
          <template v-for="(a, i) in editableAttrs" :key="a.name">
            <el-divider v-if="!i || a.group_name !== editableAttrs[i-1].group_name" content-position="left">
              {{ a.group_name || currentTypeName + '属性' }}
            </el-divider>
            <el-form-item :label="a.alias" :required="a.required">
              <ServerField v-if="spec(form.type_code,a.name)" v-model="form.attributes[a.name]"
                           :attr="a" :kind="spec(form.type_code,a.name)" />
              <el-select v-else-if="a.data_type === 'enum'" v-model="form.attributes[a.name]" clearable style="width: 100%">
                <el-option v-for="o in a.enum_options" :key="o" :label="o" :value="o" />
              </el-select>
              <el-input-number v-else-if="a.data_type === 'number'" v-model="form.attributes[a.name]"
                               :controls="false" style="width: 100%" />
              <el-switch v-else-if="a.data_type === 'bool'" v-model="form.attributes[a.name]" />
              <el-input v-else v-model="form.attributes[a.name]" />
            </el-form-item>
          </template>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增关系弹窗 -->
    <el-dialog v-model="relVisible" title="新增关系" width="520px">
      <el-form :model="relForm" label-width="100px" size="small">
        <el-form-item label="源资产" required>
          <el-select v-model="relForm.src_id" filterable remote :remote-method="q=>searchOptions('src',q)" style="width: 100%" @change="relForm.dst_id = null">
            <el-option v-for="o in options.src" :disabled="o.id===relForm.dst_id" :key="o.id" :label="`${o.name}（${o.type_name}）`" :value="o.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="关系类型" required>
          <el-select v-model="relForm.relation_type" @change="resetEnds" style="width: 100%">
            <el-option v-for="(label, key) in relLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标资产" required>
          <el-select v-model="relForm.dst_id" filterable remote :remote-method="q=>searchOptions('dst',q)" style="width: 100%">
            <el-option v-for="o in options.dst" :disabled="o.id===relForm.src_id" :key="o.id" :label="`${o.name}（${o.type_name}）`" :value="o.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="relVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveRelation">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import WidthGrip from '../../components/WidthGrip.vue'
import ServerField from './ServerField.vue'
import SpecTags from './SpecTags.vue'
import {spec,capacity,changed} from './serverSpecs'
import AssetLinks from "./AssetLinks.vue"
import { buildGroups, initialModel } from './assetMenu'
import ResourceActions from './ResourceActions.vue'
import { useAuthStore } from '../../stores/auth'
import RelationMap from './RelationMap.vue'
import {visibleRelation} from './assetGraph'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Plus, Refresh, Search, Connection, Setting, ArrowUp, ArrowDown, Download, Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../../utils/api'
import { fmtTime } from '../../utils/format'

const statusLabels = {
  in_use: '在用', idle: '闲置', maintenance: '维护中',
  missing: '失联', retired: '已退役',
}
const sourceLabels = { manual: '手工', zabbix: 'Zabbix', vcenter: 'vCenter', import: '导入' }
const envLabels = { prod: '运行环境', office: '办公环境', staging: '预发', dev: '测试' }
const builtins = {
  runs_on: '运行于', depends_on: '依赖', contains: '包含',
  same_asset: '同一资产', connected_to: '连接到',
}

const route = useRoute()
const auth = useAuthStore()
const assetTable = ref(null), selected = ref([])
const business = ref(''), tag = ref('')
const showErrors = ref(false), importSummary = ref(''), importErrors = ref([])
const filterScope = computed(() => JSON.stringify(['asset-filters',auth.username,activeType.value]))
function query() {
  page.value = 1
  return load()
}
function applyFilters(saved) {
  const fields = {keyword,cidrFilter,statusFilter,envFilter,ownerFilter,business,tag}
  for (const [k, field] of Object.entries(fields)) field.value = saved[k] || ''
  query()
}
async function refreshAssets() {
  await Promise.all([loadTypes(), query()])
}

const types = ref([])
const menuTerm = ref(''), meta = ref({}), folded = reactive({})
const loaded = ref(false), extra = ref(false)
const extraCount = computed(() => [cidrFilter,ownerFilter,business,tag].filter(f=>f.value).length)
const groups = computed(() => buildGroups(types.value,meta.value,menuTerm.value))
const writableTypes = computed(() => types.value.filter(t=>auth.isAdmin || t.access==='write'))
const canWrite = code => writableTypes.value.some(t=>t.code===code)
const activeWritable = computed(() => activeType.value ? canWrite(activeType.value) : writableTypes.value.length>0)
const canRelate = row => canWrite(row.src_type) && canWrite(row.dst_type)
function choose(code) {
  activeType.value = code
  onTypeChange()
}
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const keyword = ref('')
const cidrFilter = ref('')
const statusFilter = ref('')
const envFilter = ref('')
const ownerFilter = ref('')
const activeType = ref('')
const loading = ref(false)
const syncing = ref(false)
const importing = ref(false)
const exporting = ref(false)
const fileInput = ref(null)

const sortBy = ref('')
const sortOrder = ref('')
const colSettingVisible = ref(false)
const columnConfig = ref([])

const detailWidth = ref(930)
const drawerVisible = ref(false)
const detail = ref(null)
const detailLoading = ref(false)

const formVisible = ref(false)
const saving = ref(false)
const form = reactive({
  id: null, type_code: '', name: '', identity_key: '', owner: '',
  business_system: '', environment: '', status: 'in_use', attributes: {},
})

const relVisible = ref(false)
const relForm = reactive({ src_id: null, dst_id: null, relation_type: 'runs_on' })
const rules = ref([])
const relLabels = computed(() => ({...builtins,...Object.fromEntries(rules.value.filter(r=>visibleRelation({relation_type:r.code},{})).map(r=>[r.code,r.name]))}))
const options = reactive({src:[],dst:[]})
const requests = {src:0,dst:0}

const currentType = computed(() => types.value.find((t) => t.code === form.type_code))
const currentTypeName = computed(() => currentType.value?.name || '')
// 不展示的属性列：OneOps 上下文列、所有序列号列
const HIDDEN_ATTRS = new Set(['oneops_type', 'oneops_alias', 'oneops_raw', 'sn', 'serial_no'])
function isHiddenAttr(a) {
  return HIDDEN_ATTRS.has(a.name) || /序列号|OneOps/i.test(a.alias || '')
}

const BASE_COLUMN_DEFS = [
  { key: 'name', label: '名称', minWidth: 180, sortable: true },
  { key: 'type_name', label: '类型', width: 110, align: 'center' },
  { key: 'status', label: '状态', width: 100, align: 'center', sortable: true },
  { key: 'environment', label: '环境', width: 110, align: 'center', sortable: true },
  { key: 'owner', label: '责任人', width: 110, sortable: true },
  { key: 'business_system', label: '业务系统', width: 130, sortable: true },
  { key: 'source', label: '来源', width: 100, align: 'center', sortable: true },
  { key: 'open_ports', label: '映射端口', minWidth: 212, onlyType: 'server' },
]

function buildAvailableColumns(typeCode) {
  const base = BASE_COLUMN_DEFS.filter((c) => !c.onlyType || c.onlyType === typeCode || (c.onlyType === 'server' && ['vm','server'].includes(types.value.find(t=>t.code===typeCode)?.role)))
  const attrs = (attrDefs.value[typeCode] || [])
    .filter((a) => !isHiddenAttr(a))
    .map((a) => ({
      key: `attr:${a.name}`, label: a.alias || a.name, defaultVisible: !!a.show_in_list || ['vdisk','firewallPort'].includes(spec(typeCode,a.name)), attr: true, attrName: a.name,
      minWidth: a.data_type === 'json' ? 180 : 140, sortable: true,
    }))
  const nameCol = base.find((c) => c.key === 'name')
  const typeCol = base.find((c) => c.key === 'type_name')
  const rest = base.filter((c) => !['name', 'type_name'].includes(c.key))
  return [nameCol, typeCol, ...attrs, ...rest].filter(Boolean)
}

const visibleColumns = computed(() => {
  const avail = buildAvailableColumns(activeType.value)
  const defMap = Object.fromEntries(avail.map((c) => [c.key, c]))
  return columnConfig.value.filter((c) => c.visible).map((c) => defMap[c.key]).filter(Boolean)
})

function columnStorageKey() {
  return `asset-columns:${auth.username}:${activeType.value || 'all'}`
}

function buildColumnConfig() {
  const avail = buildAvailableColumns(activeType.value)
  let saved = []
  try {
    saved = JSON.parse(localStorage.getItem(columnStorageKey()) || '[]') || []
  } catch { saved = [] }
  const defMap = Object.fromEntries(avail.map((c) => [c.key, c]))
  const config = []
  const seen = new Set()
  for (const s of saved) {
    if (defMap[s.key] && !seen.has(s.key)) {
      config.push({ key: s.key, label: defMap[s.key].label, visible: s.visible !== false })
      seen.add(s.key)
    }
  }
  for (const def of avail) {
    if (!seen.has(def.key)) config.push({ key: def.key, label: def.label, visible: def.defaultVisible !== false })
  }
  columnConfig.value = config
}

function saveColumnConfig() {
  localStorage.setItem(columnStorageKey(), JSON.stringify(
    columnConfig.value.map(({ key, visible }) => ({ key, visible }))))
}

function moveColumn(index, delta) {
  const target = index + delta
  if (target < 0 || target >= columnConfig.value.length) return
  const list = [...columnConfig.value]
  const [item] = list.splice(index, 1)
  list.splice(target, 0, item)
  columnConfig.value = list
  saveColumnConfig()
}
const editableAttrs = computed(() => {
  const t = types.value.find((x) => x.code === form.type_code)
  if (!t) return []
  return (attrDefs.value[t.code] || []).filter((a) => a.owner !== 'discovered')
})
const ownerOptions = computed(() => {
  const set = new Set()
  items.value.forEach((i) => i.owner && set.add(i.owner))
  return [...set]
})

const attrDefs = ref({})

function statusTag(s) {
  return { in_use: 'success', idle: 'info', maintenance: 'warning',
    missing: 'danger', retired: 'info' }[s] || 'info'
}
function sourceTag(s) {
  return { manual: 'success', zabbix: 'primary', vcenter: 'warning', import: 'info' }[s] || 'info'
}
function sourceLabel(s) {
  return sourceLabels[s] || s || '-'
}
function envLabel(v) {
  return envLabels[v] || v || '-'
}
function envTag(v) {
  return { prod: 'danger', office: 'warning', staging: 'primary', dev: 'info' }[v] || 'info'
}
function isIpAttr(name) {
  return /ip/i.test(name || '')
}
function portsText(row) {
  const ports = row.open_ports || []
  return ports.map((p) => (p.public_ip ? `${p.public_ip}:` : '') + (p.public_port || '?'))
}
function formatAttr(v) {
  if (v === null || v === undefined || v === '') return '-'
  if (Array.isArray(v)) return v.join('、') || '-'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function onSortChange({ prop, order }) {
  if (!order) {
    sortBy.value = ''
    sortOrder.value = ''
  } else {
    sortBy.value = prop
    sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
  }
  page.value = 1
  load()
}

async function loadTypes() {
  const { data } = await api.get('/assets/types', {params:{include_attributes:true}})
  types.value = data || []
  if (loaded.value) activeType.value=initialModel(types.value,meta.value,activeType.value)
  attrDefs.value = Object.fromEntries(types.value.map(t=>[t.code,t.attributes || []]))
  buildColumnConfig()
}

let latest = 0
async function load() {
  if (!activeType.value) return
  const request = ++latest
  assetTable.value?.clearSelection()
  selected.value = []
  loading.value = true
  try {
    const { data } = await api.get('/assets/instances', {
      params: {
        type_code: activeType.value,
        keyword: keyword.value.trim() || undefined,
        cidr: cidrFilter.value.trim() || undefined,
        status: statusFilter.value || undefined,
        environment: envFilter.value || undefined,
        owner: ownerFilter.value || undefined,
        business_system: business.value.trim() || undefined,
        tag: tag.value.trim() || undefined,
        sort_by: sortBy.value || undefined,
        sort_order: sortOrder.value || undefined,
        page: page.value,
        page_size: pageSize.value,
      },
    })
    if (request !== latest) return
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    if (request !== latest) return
    items.value = []
    total.value = 0
    ElMessage.error(e.response?.data?.message || '获取资产列表失败')
  } finally {
    if (request === latest) loading.value = false
  }
}

function onTypeChange() {
  page.value = 1
  buildColumnConfig()
  load()
}

async function doSync() {
  syncing.value = true
  try {
    const { data } = await api.post('/assets/sync', null, { params: { source: 'all' } })
    const parts = (data.results || []).map(
      (r) => `${r.source}：新增 ${r.created}，更新 ${r.updated}，失联 ${r.missing}，待确认 ${r.pending || 0}`)
    if (data.errors?.length) ElMessage.warning(data.errors.map(e=>e.message).join("；"))
    if(parts.length) ElMessage.success(parts.join('；') || '同步完成')
    await loadTypes()
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '同步失败')
  } finally {
    syncing.value = false
  }
}

function triggerImport() {
  if (!activeType.value) {
    ElMessage.warning('请先选择具体资产类型，再执行导入')
    return
  }
  fileInput.value?.click()
}

async function doImport(evt) {
  const file = evt.target.files?.[0]
  evt.target.value = ''
  if (!file) return
  importing.value = true
  try {
    const { data } = await api.post('/assets/import', file, {
      params: { type_code: activeType.value, filename: file.name },
      headers: { 'Content-Type': 'application/octet-stream' },
    })
    const msg = `新增 ${data.created}，更新 ${data.updated}，跳过 ${data.skipped}`
    if (data.errors?.length) {
      importSummary.value = msg
      importErrors.value = data.errors
      showErrors.value = true
    } else {
      ElMessage.success(`导入完成：${msg}`)
    }
    await loadTypes()
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '导入失败')
  } finally {
    importing.value = false
  }
}

async function doExport(format) {
  if (!activeType.value) return
  exporting.value = true
  try {
    const { data } = await api.get('/assets/export', {
      params: { type_code: activeType.value, format },
      responseType: 'blob',
      // 导出失败时由本组件统一提示，避免与全局拦截器重复弹窗
      _silentError: true,
    })
    const typeName = activeType.value
      ? (types.value.find((t) => t.code === activeType.value)?.name || '资产')
      : '资产中心'
    const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    const url = URL.createObjectURL(data)
    const a = document.createElement('a')
    a.href = url
    a.download = `${typeName}_${stamp}.${format}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(await exportErrorText(e))
  } finally {
    exporting.value = false
  }
}

// blob 响应体里取不到 JSON 错误信息，需要读 Blob 文本
async function exportErrorText(e) {
  const data = e.response?.data
  if (data instanceof Blob) {
    try {
      const text = await data.text()
      const parsed = JSON.parse(text)
      return parsed.message || parsed.detail || '导出失败'
    } catch {
      return '导出失败'
    }
  }
  return data?.message || data?.detail || '导出失败'
}

const trail=ref([]), detailTab=ref('info')
const typeNames=computed(()=>Object.fromEntries(types.value.map(t=>[t.code,t.name])))
function visit(row){ openDetail(row,[...trail.value,detail.value.id]) }
function goBack(){ openDetail({id:trail.value.at(-1)},trail.value.slice(0,-1)) }
let detailRequest=0
async function openDetail(row, history=row===detail.value ? trail.value : []) {
  const request=++detailRequest
  const same=row===detail.value
  drawerVisible.value = true
  detailLoading.value = true
  if(!history.length && !same && !trail.value.length) detail.value = null
  try {
    const { data } = await api.get(`/assets/instances/${row.id}`)
    if(request!==detailRequest)return
    trail.value=history
    if(!same)detailTab.value='info'
    data.relations=(data.relations||[]).filter(r=>visibleRelation(r,relLabels.value))
    detail.value = data
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '获取详情失败')
  } finally {
    if(request===detailRequest)detailLoading.value = false
  }
}

function openCreate() {
  Object.assign(form, {
    id: null, type_code: activeType.value || writableTypes.value[0]?.code || '',
    name: '', identity_key: '', owner: '', business_system: '',
    environment: '', status: 'in_use', attributes: {},
  })
  formVisible.value = true
}

let originalAttrs={}
function openEdit(row) {
  originalAttrs=JSON.parse(JSON.stringify(row.attributes || {}))
  Object.assign(form, {
    id: row.id, type_code: row.type_code, name: row.name,
    identity_key: row.identity_key, owner: row.owner || '',
    business_system: row.business_system || '', environment: row.environment || '',
    status: row.status, attributes: JSON.parse(JSON.stringify(originalAttrs)),
  })
  formVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写名称')
    return
  }
  // 新建时校验全部必填；编辑时只校验本次提交涉及的字段（存量缺失不阻塞其它修改）
  const attrs = form.id ? changed(form.attributes,originalAttrs) : form.attributes
  const missing = editableAttrs.value.filter((a) => {
    if (!a.required) return false
    if (form.id) return a.name in attrs && String(attrs[a.name] ?? '').trim() === ''
    return String(attrs[a.name] ?? '').trim() === ''
  })
  if (missing.length) {
    ElMessage.warning(`请填写必填项：${missing.map((a) => a.alias || a.name).join('、')}`)
    return
  }
  saving.value = true
  try {
    if (form.id) {
      await api.put(`/assets/instances/${form.id}`, {
        name: form.name, status: form.status, owner: form.owner,
        business_system: form.business_system, environment: form.environment,
        ...(Object.keys(attrs).length ? {attributes:attrs} : {}),
      })
    } else {
      await api.post('/assets/instances', {
        type_code: form.type_code, name: form.name,
        identity_key: form.identity_key, owner: form.owner,
        business_system: form.business_system, environment: form.environment,
        status: form.status, attributes: form.attributes,
      })
    }
    ElMessage.success('保存成功')
    formVisible.value = false
    await loadTypes()
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`确认删除资产「${row.name}」？`, '删除确认', { type: 'warning' })
  } catch { return }
  try {
    await api.delete(`/assets/instances/${row.id}`)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '删除失败')
  }
}

async function searchOptions(side, keyword='') {
  const request = ++requests[side]
  const rule = rules.value.find(r=>r.code===relForm.relation_type)
  const type_code = types.value.find(t=>t.id===rule?.[side+'_type'])?.code
  try {
    const {data} = await api.get('/assets/instances',{params:{keyword,type_code,page_size:50}})
    if (requests[side] !== request) return
    const rows = data.items || []
    if (side==='src' && detail.value && relForm.src_id===detail.value.id && !rows.some(o=>o.id===detail.value.id)) rows.unshift(detail.value)
    options[side] = rows.filter(t=>canWrite(t.type_code))
  } catch { ElMessage.error('资产查询失败') }
}
function resetEnds() {
  const rule = rules.value.find(r=>r.code===relForm.relation_type)
  relForm.src_id = !rule || detail.value?.type_id===rule.src_type ? detail.value?.id : null
  relForm.dst_id = null
  options.src = []
  options.dst = []
  searchOptions('src')
  searchOptions('dst')
}
async function loadRules() {
  try { rules.value = (await api.get('/assets/relation-types')).data }
  catch { ElMessage.warning('自定义关系读取失败') }
}

function openRelationCreate() {
  relForm.src_id = detail.value?.id || null
  relForm.dst_id = null
  relForm.relation_type = 'runs_on'
  loadRules()
  resetEnds()
  relVisible.value = true
}

async function saveRelation() {
  if (!relForm.src_id || !relForm.dst_id) {
    ElMessage.warning('请选择源与目标资产')
    return
  }
  saving.value = true
  try {
    await api.post('/assets/relations', {
      src_id: relForm.src_id, dst_id: relForm.dst_id,
      relation_type: relForm.relation_type,
    })
    ElMessage.success('关系已建立')
    relVisible.value = false
    if (detail.value) await openDetail(detail.value)
    await load()
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '建立关系失败')
  } finally {
    saving.value = false
  }
}

async function adopt(row) {
  try {
    await api.post(`/assets/relations/${row.id}/adopt`)
    ElMessage.success('已采纳为人工确认')
    if (detail.value) await openDetail(detail.value)
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '操作失败')
  }
}

async function removeRelation(row) {
  try {
    await api.delete(`/assets/relations/${row.id}`)
    ElMessage.success('已删除')
    if (detail.value) await openDetail(detail.value)
  } catch (e) {
    ElMessage.error(e.response?.data?.message || '删除失败')
  }
}

onMounted(async () => {
  loadRules()
  // 支持从其它页面带参跳转：/assets?type=server&keyword=web-01 或 ?cidr=192.168.1.0/24
  const qType = String(route.query.type || '').trim()
  const qKeyword = String(route.query.keyword || '').trim()
  const qCidr = String(route.query.cidr || '').trim()
  const qStatus = String(route.query.status || '').trim()

  if (qKeyword) keyword.value = qKeyword
  if (route.query.ip) keyword.value=String(route.query.ip)
  if (qCidr) cidrFilter.value = qCidr
  if (qStatus) statusFilter.value = qStatus
  const [, response] = await Promise.all([loadTypes(),api.get('/assets/model-groups')])
  meta.value = response.data
  if (!types.value.length) { loaded.value=true; return }
  let preferred=qType
  const ci=Number(route.query.ci)
  if (ci) {
    await openDetail({id:ci})
    preferred=detail.value?.type_code || preferred
  } else if (route.query.ip) {
    try {
      const {data}=await api.get('/assets/lookup',{params:{ip:String(route.query.ip)}})
      const matches=data.items.filter(row=>row.match_type==='ip')
      if (!preferred) preferred=matches[0]?.type_code
      if (matches.length===1 && matches[0].type_code===preferred) await openDetail(matches[0])
    } catch { ElMessage.warning('未能定位 IP 对应的资产模型') }
  }
  activeType.value=initialModel(types.value,meta.value,preferred)
  loaded.value=true
  extra.value=!!qCidr
  buildColumnConfig()
  await load()
})
</script>

<style scoped>
.detail-bar{display:flex;gap:16px;align-items:center}.detail-bar a{margin-left:auto;font-size:13px;color:var(--el-color-primary)}
.asset-workspace { display:grid; grid-template-columns:clamp(205px,17vw,254px) minmax(0,1fr); gap:16px; align-items:start }
aside { background:var(--el-bg-color); padding:12px; border:1px solid var(--el-border-color-light); border-radius:8px; max-height:calc(100vh - 225px); overflow:auto; position:sticky; top:12px }
aside button { padding:9px 10px; display:flex; gap:6px; align-items:center; text-align:left; color:var(--el-text-color-regular); font:inherit; font-size:14px; cursor:pointer; background:none; width:100%; border:0; border-radius:6px }
aside small { margin-left:auto; color:var(--el-text-color-secondary); font-variant-numeric:tabular-nums; white-space:nowrap }
aside em { font-size:11px; font-style:normal; white-space:nowrap; opacity:.75 }
aside section { border-top:1px solid var(--el-border-color-lighter); margin-top:6px; padding-top:5px }
aside .group { font-weight:600; color:var(--el-text-color-primary) }

aside .model { padding-left:28px; overflow-wrap:anywhere }
aside button:hover { background:var(--el-fill-color-light) }
aside .current { background:var(--el-color-primary-light-9); color:var(--el-color-primary); font-weight:600; box-shadow:inset 3px 0 var(--el-color-primary) }
.asset-workspace .toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center }
.heading { padding-bottom:14px; margin-bottom:14px; border-bottom:1px solid var(--el-border-color-lighter) }
.heading strong { font-size:17px }
.heading .flex-grow { flex:1 }
.heading .el-button { margin:0 }
@media(max-width:960px) {
  .asset-workspace { grid-template-columns:minmax(0,1fr) }
  aside { max-height:220px; position:static }
}
.sec-title {
  margin: 20px 0 10px;
  font-size: 14px;
}
.col-row {
  display: flex;
  align-items: center;
  padding: 6px 4px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}
</style>
