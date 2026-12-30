# 自定义脚本

只需特殊筛选时，用脚本定位，再按部件用 [`review.py` 换字](edit.md)。直接操作 XML 时可复用以下内部函数。`pkg` 是只读打开的 `ZipFile`，`changes` 将部件路径映射到 XML 根节点或字节串。

| 任务 | 用法 |
|---|---|
| 定位文字 | [review](../scripts/review.py) 的 `stories(pkg)` 返回部件路径到角色的映射。按 `enumerate(root.iter(W+"p"), 1)` 编段号，`final_text(describe(p, False, search=True))` 与 `inspect --find` 的检索口径一致。 |
| 读取部件 | [package_io](../scripts/package_io.py) 的 `xml(pkg, path)` 返回 XML 根节点。`relpath(part)` 取源部件的关系文件路径。跳过外部关系，用 `target(part, ref)` 解析内部目标。 |
| 修改属性 | [formatting](../scripts/formatting.py) 的 `put(parent, tag, **attrs)` 更新或插入单个子节点。传不带 `w:` 的名称，按 `ORDER` 中已定义的顺序插入。 |
| 新增部件 | [native](../scripts/native.py) 的 `parts = Parts(pkg)` 持有正文 `parts.doc` 和待写入的 `parts.changes`。`parts.create(path, mime, data)` 登记部件及内容类型，`parts.link(kind, path)` 建立正文关系。图表等显式引用才需写入返回的关系 ID。 |
| 保存副本 | `package_io.save(pkg, output, changes)` 只新建文件，回读改动部件的字节。`review.save(..., verify=函数)` 另将重开的 ZIP 交给回调。核对失败须抛异常，返回 `False` 无效。 |

## 给正文唯一的顶层表补充替代说明

沿用 [SKILL.md](../SKILL.md#定位与修改) 的 `S`、`T` 和 `py`。将下段保存为 `$T/edit.py`，按实际表格填写说明。已有说明、目标不唯一或开启修订时停止。

```python
import sys
from zipfile import ZipFile

_, scripts, src, dst, description = sys.argv
sys.path.insert(0, scripts)
from formatting import put
from native import Parts
from package_io import xml
from review import MAIN, W, save
from sections import require_untracked, settings

def properties(root):
    table, = root.findall(f"{W}body/{W}tbl")
    props, = table.findall(W+"tblPr")
    return props

def verify(saved):
    props = properties(xml(saved, MAIN))
    node, = props.findall(W+"tblDescription")
    if node.get(W+"val") != description:
        raise ValueError("表格说明回读不符")

with ZipFile(src) as pkg:
    parts = Parts(pkg)
    require_untracked(settings(parts)[1])
    props = properties(parts.doc)
    if props.find(W+"tblDescription") is not None or not description.strip():
        raise ValueError("已有说明或新说明为空")
    put(props, "tblDescription", val=description)
    save(pkg, dst, parts.changes, verify=verify)
```

```bash
"${py[@]}" "$T/edit.py" "$S/scripts" input.docx revised.docx '各组的样本量与平均值'
```

回调只查指定条件。改动关系或新增部件时再做[结构检查](edit.md#结构检查)，可能重排时按[影响范围](../SKILL.md#按影响验证)预览。
