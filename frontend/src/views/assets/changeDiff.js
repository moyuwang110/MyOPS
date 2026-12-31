const labels = {
  name:'名称', alias:'别名', owner:'责任人', status:'状态', tags:'标签',
  business_system:'业务系统', environment:'环境', is_deleted:'已删除',
  group_id:'分组 ID', type_id:'模型 ID', position:'排序', sort_order:'排序',
  required:'必填', unique_flag:'单字段唯一', unique_group:'组合唯一',
  enum_options:'枚举选项', data_type:'数据类型', group_name:'属性分组',
  src_type:'源模型', dst_type:'目标模型', cardinality:'数量限制',
  src_id:'源资产', dst_id:'目标资产', relation_type:'关系编码', code:'编码',
}
function parse(value) {
  if (typeof value !== 'string' || !value.startsWith('{')) return value
  try { return JSON.parse(value) } catch { return value }
}
function format(value) {
  if (value === undefined || value === null || value === '') return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}
export function diffRows(row) {
  const result = []
  function walk(key, a, b) {
    if (JSON.stringify(a) === JSON.stringify(b)) return
    const object = v => v && typeof v === 'object' && !Array.isArray(v)
    if ((object(a) || !a) && (object(b) || !b) && (object(a) || object(b))) {
      const keys = new Set([...Object.keys(a || {}), ...Object.keys(b || {})])
      for (const k of keys) {
        const label = key === 'attributes' ? '属性 · '+k : Object.hasOwn(labels,k) ? labels[k] : k
        walk(label, a?.[k], b?.[k])
      }
    } else result.push({field:key, before:format(a), after:format(b)})
  }
  walk(row.field || '变更', parse(row.old_value), parse(row.new_value))
  return result
}
