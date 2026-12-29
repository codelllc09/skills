# PDF 回归

2026-12-29 · 基线脚本 Git blob 为 `pages.py` ce08a09、`forms.py` 240737a、`typeset.py` f97b043。Node 22.23.4、uv 0.12.10、Python 3.14.7，依赖按技能锁文件。四题均保留原件。

| 题号与输入 | 指令及验收 | 基线 | 修复后 |
|---|---|---|---|
| P1 · al_0_0 | 只填主申请人姓、名、邮箱、带前导零的邮编，联名区不变 | 4/4 | 4/4 |
| P2 · al_7_0 | 中文填名、姓、单位、职务，保留中间名空栏和下划线 | 4/4 | 4/4 |
| P3 · 虚构申请表 | 标出第 2 页姓名框，居中填林小舟。保留封面、裁切、旋转和邻字 | 无标框命令。90° 页框顶实为 56 pt，报告 44 pt，字压线 | 框顶 56 pt，三字完整，框外零变化 |
| P4 · 虚构报名表 | 上午改下午，地点导出值 E 显示 East Wing。核对可编辑版与打印版，保留编号和链接 | 交互版正确，打印版右移 18 pt、上移 12 pt | 两版均选下午，标名正确，打印版无表单 |

[自建题](samples.py)由测试临时生成。P4 在 Poppler 26.08.0、144 dpi 下两版差异从 40,066 像素降到 0。单字段复现两次，移除页尾平移后归零。PDFium 另验选中圆心及文字区域。

- 额外回归覆盖四种方向和共享内容流。原先只填一页却在另一页出现相同文字，现邻页像素不变。
- 反例单计。同名冲突始终拒绝。新增拦截隐藏、裁切、空选中外观及仅带目录认证标记的写入。

## 局部修改与定稿

以 `7ec0e9e` 为基线。沿用原件，所有拒绝均不得留下成品。

| 题号与指令 | 基线 | 验收 |
|---|---|---|
| P5 · 两页票据，只改首页编号 | 次页重复选项挡住查阅和填写 | 首页回读 C-305，次页值、选项和像素不变。直接改歧义选项或定稿须拒绝 |
| P6 · 同一改动，提交可编辑版或生成静态稿 | 次页有值无外观，静态稿漏印 | 两种交付均拦截空外观。普通草稿可改，正常表单可定稿 |
| P7 · 只预览首页的框 | 次页越界导致失败 | 只出首页预览，全量预览与写入仍拦截次页越界 |
| P8 · 阅读器生成外观，只改首页编号 | `ec22943` 关闭全局开关，次页场地值仍在却消失 | 保持原开关，两种引擎渲染次页均无像素变化。重建外观时检查整表 |
| P9 · 同一编号显示在两页 | 已能同步 | 局部回读优化后两页仍同时更新，场地不变。独立字段跨页重名须拒绝 |
| P10 · 24 页各一栏，改首页编号 | `07cfb83` 写后重读 24 个控件 | 输入均查 24 个。写后小改读 1 个，定稿读 24 个。另验其余 23 个值不变 |
| P11 · 24 页日程，预览第 17 页 | `2e2d5b4` 加载编辑库，选错页留下空目录 | 只生成 1 张 1000×600 PNG，像素与原版相同。页码错误可原路径重试 |

## 复跑

仓库根目录运行。`OFFICE_CJK_FONT` 指向可嵌入中文 TTF，实测用 Droid Sans Fallback。未设置时 P3 仅测拉丁字母，P2 要求补字体。

```bash
flock -s . env OFFICE_TESTS=1 node --test --test-name-pattern='^(pdf |standalone skills )' tests/office.test.mjs
flock -s . env OFFICE_TESTS=1 node --test tests/office/pdf/forms.test.mjs
```

可选计时。把基线版本的脚本放在仓外临时目录，`BASE` 指向其中的 `pages.py`。每版本预热一次，交替七次，计 Python 进程启动到命令退出，另验成品。共享机器的耗时不作 CI 门槛。

对照 `7ec0e9e`，单核实测中位数（范围），单位 ms。P10 省去排版库和无关页回读，523（509–564）降至 389（386–459）。P11 省去编辑库，418（398–433）降至 165（157–176）。均无失败。

```bash
uv run --isolated --frozen --no-build --no-python-downloads --project skills/pdf \
  python -B tests/office/pdf/timing.py "$BASE"
```

P1、P2 取自 [FormGym 541d276](https://github.com/mtoles/FormGym/tree/541d2761326d9738dc82444d8ebffba49aa4b0b4)。[MIT 许可](https://github.com/mtoles/FormGym/blob/541d2761326d9738dc82444d8ebffba49aa4b0b4/LICENSE.md)适用于软件和文档，原表权利另计。只在仓外私有目录按题取 `pngs/$id.png`、`annotations/$id.json`、`targets/${id}_targets.json`，用后清理。

```bash
id=al_0_0  # 或 al_7_0，D 指向上述目录
uv run --isolated --frozen --no-build --no-python-downloads --project skills/pdf \
  python -B tests/office/pdf/public_case.py "$D" "$id"
```

原图按 144 dpi 封成单页 PDF，用虚构资料和看空表估出的框回放。生成后才读评分标注，按[论文 §6.2](https://aclanthology.org/2026.eacl-long.175.pdf)检查原文与文字中心，另验框内有墨迹、框外不变。仅抽测图像放置，未测自动找框、全表或扫描分支。

本机 Poppler 26.05.0 渲染未嵌入的 Helvetica 时出现方框，已用系统版和 PDFium 交叉查看。签名仅测合成标记，桌面阅读器重存和纸质打印待验。
