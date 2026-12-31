#!/usr/bin/env python3
"""Run on the VEOPS Docker host. Writes a configuration-only JSON document to stdout."""
import json
import subprocess

queries = {
    "groups": "id,name,`order` from c_ci_type_groups",
    "members": "group_id,type_id,`order` from c_ci_type_group_items",
    "types": "id,name,alias,unique_id,enabled,`order` from c_ci_types",
    "attrs": "id,name,alias,value_type,is_choice,is_list,is_unique,is_index,is_bool,is_reference,is_computed from c_attributes",
    "links": "type_id,attr_id,`order`,is_required,default_show from c_ci_type_attributes",
    "sections": "id,type_id,name,`order` from c_ci_type_attribute_groups",
    "items": "group_id,attr_id,`order` from c_ci_type_attribute_group_items",
    "relations": "id,parent_id,child_id,relation_type_id,`constraint`,parent_attr_ids,child_attr_ids from c_ci_type_relations",
    "verbs": "id,name from c_relation_types",
    "constraints": "type_id,attr_ids from c_c_t_u_c",
    "inheritance": "parent_id,child_id from c_ci_type_inheritance",
}
for kind in ("texts","integers","floats"):
    queries[kind] = "attr_id,value from c_choice_" + kind

sql = ["START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;"]
for key, query in queries.items():
    cols, table = query.split(" from ")
    args = ",".join("'"+c.strip("`")+"',"+c for c in cols.split(","))
    cond = "deleted=0"
    if key == "attrs":
        cond += " and coalesce(is_password,0)=0"
    if table.startswith("c_choice"):
        cond += " and attr_id in (select id from c_attributes where deleted=0 and is_choice=1 and coalesce(is_password,0)=0)"
    sql.append(f"select json_array('{key}',json_object({args})) from {table} where {cond} order by id;")
sql.append("ROLLBACK;")
cmd = ["docker","exec","-i","cmdb-db","sh","-c",
       'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -N -B --raw --default-character-set=utf8mb4 cmdb']
lines = subprocess.check_output(cmd,input="\n".join(sql).encode()).decode().splitlines()
data = {key: [] for key in queries}
for line in lines:
    key, item = json.loads(line)
    data[key].append(item)
print(json.dumps(data,ensure_ascii=False))
