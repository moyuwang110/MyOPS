const servers = new Set(['ve_server','ve_yewu_vserver','ve_oa_vserver','ve_feiliservers'])
const systems = ['Windows Server 2019','Windows Server 2022','Rocky Linux 9','Rocky Linux 10','Ubuntu']
const presets = {
  ram_size: [2,4,8,12,16,24,32,48,64,96,128,192,256,512,1024],
  cpu_count: [1,2,4,6,8,12,16,24,32,48,64,96,128],
  vdisk: [50,100,150,200,500,40,80,120,250,300,400,600,800,1000,2000,4000],
  firewallPort: [22,53,80,443,1433,1521,3306,3389,5432,6379,8080,8443]
}
export function spec(code, key) {
  if (!servers.has(code)) return ''
  if (key==='os_version' || key==='feilios') return 'os'
  return Object.hasOwn(presets,key) ? key : ''
}
export function items(value) {
  if (Array.isArray(value)) return [...value]
  if (value==null || value==='') return []
  if (typeof value==='string' && value.trim().startsWith('[')) {
    try { const parsed=JSON.parse(value); if(Array.isArray(parsed)) return parsed } catch {}
  }
  return [value]
}
export function capacity(v) {
  const s=String(v??'').trim()
  return /^\d+(\.\d+)?$/.test(s) && Number(s)>0 ? s+'G' : s
}
export function choices(kind,attr) {
  if (kind==='os') {
    const options=attr.enum_options || []
    return [...new Set([...systems.filter(o=>attr.data_type!=='enum'||options.includes(o)),...options])]
  }
  return presets[kind].map(String)
}
export function changed(values,original) {
  return Object.fromEntries(Object.entries(values).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(original[k])))
}
export function sizeValue(value) {
  const s=String(value||'').trim().toUpperCase()
  if(!/^\d+(?:\.\d+)?(?:[GMT]B?)?$/.test(s) || !(parseFloat(s)>0)) return null
  return s.replace(/GB?$/,'')
}
