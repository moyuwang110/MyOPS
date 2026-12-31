"""共享手工录入和导入校验；批次只构建一次唯一键索引。"""
from app.core.exceptions import BizError


def clean_definition(attr, payload):
    for key in ("group_name", "unique_group"):
        if key in payload:
            setattr(attr, key, (payload[key] or "").strip())
    if attr.data_type == "enum":
        attr.enum_options = list(dict.fromkeys(x.strip() for x in attr.enum_options if x.strip()))
        if not attr.enum_options:
            raise BizError("枚举属性至少需要一个选项")
    else:
        attr.enum_options = []


def text(value):
    return "" if value is None else str(value).strip()


class AttributeRules:
    def __init__(self, defs, rows):
        self.defs = defs
        groups = {}
        self.keys = []
        for name, spec in defs.items():
            if spec["unique_flag"]:
                self.keys.append((name,))
            if spec.get("unique_group"):
                groups.setdefault(spec["unique_group"], []).append(name)
        self.keys.extend(tuple(names) for names in groups.values() if len(names) > 1)
        self.index = {}
        self.previous = {}
        if self.keys:
            for row in rows:
                if not row.is_deleted:
                    self.record(row.identity_key, row.attributes or {})

    def entries(self, attrs):
        for names in self.keys:
            values = tuple(text(attrs.get(n)) for n in names)
            if all(values):
                yield names, values

    def record(self, identity, attrs):
        for entry in self.previous.get(identity, ()):
            self.index[entry].discard(identity)
        self.previous[identity] = list(self.entries(attrs))
        for entry in self.previous[identity]:
            self.index.setdefault(entry, set()).add(identity)

    def validate(self, attrs, identity=None, touched=None):
        for name, spec in self.defs.items():
            if touched is not None and name not in touched:
                continue
            value = text(attrs.get(name))
            label = spec["alias"] or name
            if not value and spec["required"] and spec["owner"] != "discovered":
                raise BizError(f"必填字段未填写：{label}", code="invalid_param")
            if value and spec["data_type"] == "enum" and spec["enum_options"]:
                if value not in spec["enum_options"]:
                    raise BizError(f"{label} 的值不在枚举选项中")
        for entry in self.entries(attrs):
            if self.index.get(entry, set()) - {identity}:
                labels = [self.defs[n]["alias"] or n for n in entry[0]]
                raise BizError("唯一约束冲突：" + " + ".join(labels), code="duplicate", http_status=409)
