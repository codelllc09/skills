# codelllc09/skills

agent skills 集合，SKILL.md 标准，任何支持 Agent Skills 的 agent 可用。

```bash
git clone https://github.com/codelllc09/skills && bash skills/install.sh   # 复现全部，重跑即更新
npx skills@latest add codelllc09/skills -a pi                               # 只装本仓库的 skill
```

`install.sh` 按 `skills.yaml` 装到用户级 `~/.agents/skills/`（pi、Codex 共读）：清单在 yaml，注释掉或删掉条目即不装；末行打印各源锚点。标 † 的对 Codex 隐藏（Codex 自带同类能力），仅显式点名可用。

升级 [git-guard](skills/git-guard/SKILL.md#升级) 时，`install.sh` 自动检查已登记仓库，只补装或刷新默认私有目录的独立标准门禁。首次安装和同版重装跳过。

`media-analysis` 和 `visualize` 各自用 uv 和本机 Python 3.11–3.14 按需创建私有 `.venv`。项目内安装（`<项目>/.agents/skills/` 及其他非全局路径）复用 uv 共享缓存；全局安装（`~/.agents/skills/`，旧版 `~/.pi/agent/skills/` 同）不读写 uv 缓存。只取字幕、包装 HTML 或导出 SVG 无需环境。用 `install.sh` 更新可保留环境、模型和缓存。用 npx 重装可能清空这些文件。

```bash
bash install.sh --sync-uv-skill skills/media-analysis "$HOME/.agents/skills/media-analysis"  # 单独更新
bash install.sh --sync-uv-skill skills/visualize "$HOME/.agents/skills/visualize"
```

离线使用前，在已安装的 `visualize` 目录运行 `python3 scripts/run.py setup`。Chromium 和字体另备，见 [SKILL.md](skills/visualize/SKILL.md)。

`uv_skills` 可用 [install-files.txt](skills/visualize/install-files.txt) 补充发布文件，每行一个相对路径，仅文件名支持通配符。

只更新文档四件套、替换旧版同名安装（如有本地修改先备份）：

```bash
npx skills add . -g -a pi -s docx -s xlsx -s pptx -s pdf
```

四件套用 uv 和本机 Python 3.11–3.14 按锁文件临时运行。Word、PPT 新建模板另用 Node 22 与 npm。首次取依赖需联网或已有缓存。小改只回读改动点，大改或一次性交付做完整验收。重算和 Office 预览需 LibreOffice，逐页导图需 Poppler。

用 `OFFICE_TESTS=1 node --test tests/office.test.mjs` 跑文档回归。`OFFICE_RENDER=1` 启用重算和预览。可选 `OFFICE_SCHEMAS`、`OFFICE_CJK_FONT`、`OFFICE_TESSDATA` 分别指定 ECMA-376 第 4 部分 ZIP、中文 TTF 和含英文模型的 OCR 数据目录。

旧版升级后，首次使用 SenseVoice 会将依赖补到主环境。验证成功后可清理旧的 `sensevoice/.venv`，保留模型目录 `.models/sensevoice`。

Windows：先装 Git for Windows（pi 原生 Windows 的 bash 工具默认用 Git Bash）；用 `bash skills/install.sh`，或 `powershell -ExecutionPolicy Bypass -File skills/install.ps1`（薄包装，只转调 `install.sh`）。Python 脚本自动探测 `python3`/`python`/`py`。

## 本仓库包含以下 skill

- [docx](skills/docx/SKILL.md) †：Word 排版、修订批注、脚注尾注、控件填表、原生图表与交叉引用
- [xlsx](skills/xlsx/SKILL.md) †：Excel 建表、局部编辑、重算、输入试算与跨文档数字核对
- [pptx](skills/pptx/SKILL.md) †：PowerPoint 母版、复制重排、图表数据更新、表格验算与单页预览
- [pdf](skills/pdf/SKILL.md) †：PDF 生成、取表、分合页、字段恢复、中文填表、叠字与选页 OCR
- code-review †：对指定改动做只读、缺陷优先的审查，返回全部可执行发现
- fork-join：大活拆成自包含简报、多会话/子代理并行执行，再逐项回收（手动触发）
- remote-ops：远程设备清单与 ssh/rsync/scp 操作；主机清单在本机，不入库
- git-guard：仓库守护——push 隐私门禁 hook、历史清洗、防灾加固、npm 发版
- isolated-test †：隔离验证四档（L1 临时 HOME / L2 bwrap / L3 容器 / L4 VM）——选档、断言、报告
- visualize †：可视化与交互工具——单页 HTML（图表、地图、mockup、说明插图、仪表盘、日历/瀑布/火焰图/堆栈等 widget、静态 SVG 图），按需导出 PNG
- media-analysis †：分析本地文件或网络链接中的音视频，支持字幕提取、长音频转写、区分说话人、分段浏览、稳像与跟踪、音画对齐。[使用说明](skills/media-analysis/SKILL.md)

## 推荐的第三方 skill

原件不入本仓，只记装法。

- pr：写 PR 描述；来自 mattpocock/skills，npx 装
- leaferjs：Canvas 2D 图形应用（无限画布、海报/图形编辑器、分镜、小游戏）的开发指南、API 与插件索引、官方示例；来自 leaferjs/leafer-ai，npx 装
- diagnosing-bugs：疑难 bug 与性能回归的诊断循环——先建可复跑的红灯回路，再最小化/假设/观测/修复/回归；来自 mattpocock/skills，npx 装
- benchmark-checklist：报性能数字前的七问核查（限速器、配置公平、物理上限、错误、可复现、收益占比、工作是否真发生）；来自 cursor/plugins 的 pstack，稀疏拉取后删手动触发标记与悬空 playbook 段
- blast-radius：改动影响半径——找出改动赖以安全的那个事实，并用真代码跑一遍证明；来自 cursor/plugins 的 pstack，稀疏拉取后删 3 处指向 pstack 其它 skill 的引用（手动触发）
- skill-creator †：新建与体检 skill；来自 openai/codex，稀疏拉取后打 4 处本地适配
- tui-test：终端 TUI 应用的控制与测试；来自 microsoft/tui-test，按本机 CLI 版本钉 tag 克隆
