# 车道：Mermaid

适用：节点和连线就能说清的静态结构。用户要精美版式、品牌、PNG 进文档或 PPT，或类型 Mermaid 没有 → 改走 `static-diagram.md`。

## 类型映射

| 要表达 | Mermaid |
|---|---|
| 流程、决策 | `flowchart` |
| 时序、消息 | `sequenceDiagram` |
| 状态与迁移 | `stateDiagram-v2` |
| 实体关系 | `erDiagram` |
| 类、接口 | `classDiagram` |
| 依赖、层级、旅程、甘特 | `gitGraph`、`journey`、`gantt` |

## 写法

- 直接输出 fenced `mermaid` 块，不落盘。
- 节点 id 用稳定英文，标签用用户的语言；方向用 `flowchart LR/TB`；相关节点用 `subgraph` 分组。
- 超过约 20 个节点拆成总览加子图，自动布局在大图上会糊。
- `xychart`、`pie` 只用于无数据的随手示意；有真实数据走 `data-figure.md`。

## 出图（用户要 PNG/SVG 时）

本机 `mmdc` 12.2.0（Linux 装在 `~/.local/bin`，Windows 走 npm 全局 bin，PATH 可达即可）。参数以 `mmdc --help` 为准，常用：

```bash
mmdc -i in.mmd -o out.png -c <skill-dir>/lanes/mermaid-cjk.json -t default -b white -s 2
```

- 必带 `-c`：Mermaid 默认按 200px 折宽，中文会在字中间断行；配置里放开了折宽、指定 Noto Sans CJK、去掉了时序图底部重复的参与者框
- `-t` 主题、`-b` 背景色、`-s` 缩放（提高清晰度）、`-C` 页面 CSS
- 没有宽度参数；尺寸靠 `-s` 和 CSS
- 格式由 `-o` 的扩展名决定
- 输出落到全局规则的位置；源文件同目录同名 `.mmd`
- 语法错会直接失败并打印解析错误，改源文件重跑
