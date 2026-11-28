# codelllc09/skills

自建 agent skills，SKILL.md 标准，任何支持 Agent Skills 的 agent 可用。

```bash
npx skills@latest add codelllc09/skills -a pi   # -a 换成 codex / cursor / …；省略则交互选择
npx skills@latest update                         # 更新
```

| skill | 用途 |
|---|---|
| code-review | 对指定改动做只读、缺陷优先的审查，返回全部可执行发现 |
| fork-join | 大活拆成自包含简报、多会话/子代理并行执行，再逐项回收（手动触发） |
| loupe | 单图本地像素统计 + 离线 OCR（RapidOCR），给无视觉或看不准的模型用 |
| remote-ops | 远程设备清单与 ssh/rsync/scp 操作；主机清单在本机 `~/.config/remote-ops/hosts.json`，不入库 |
| git-guard | 仓库守护：push 隐私门禁 hook、历史清洗、防灾加固、npm 发版 |

第三方 skill 不在此仓；code-review 的来源致谢见其 NOTICE.md。

## 许可

MIT。`code-review` 为 Apache-2.0（衍生自 OpenAI codex），见其目录内 LICENSE.txt。
