# DOCX 公开问题清单

2026-12-30 核对。同因合并。链接指向 GitHub 原始记录，I 是 issue，PR 是改动提议。外部状态不决定本地结论。测试名来自本仓库 `tests/office/docx`。

## 待验

- [ ] **核心属性的 XSD** [I#1864](https://api.github.com/repositories/1061953414/issues/1864)。`docProps/core.xml` 目前只查 XML 及关系，按标准验收时列入 `schema_skipped`。

## 桌面 Word 实测

- [x] ~~桌面列表重启~~ [I#40814](https://api.github.com/repositories/965415649/issues/40814)。Word 16.0.20625 另存重开并核对 PDF，81、82 之后的两项为圆点，新组从 1、2 开始，续编为 3。
- [x] ~~批注、脚注和跨页表格的原生回读~~ [I#53077](https://api.github.com/repositories/965415649/issues/53077) [I#570](https://api.github.com/repositories/1061953414/issues/570)。Word 另存重开后，点批注和范围批注各有一条回复，脚注文本正确。三页均有表头，48 行数据连续。未见修复提示。批注按原生对象核对，未检查侧栏外观。

## 已修复

- [x] ~~Windows 中文及空格路径预览~~ [I#24210](https://api.github.com/repositories/965415649/issues/24210) [I#27957](https://api.github.com/repositories/965415649/issues/27957) [I#30649](https://api.github.com/repositories/965415649/issues/30649) [I#2144](https://api.github.com/repositories/1061953414/issues/2144) [PR#2372](https://api.github.com/repositories/1061953414/pulls/2372)。Windows 11、Writer 25.2.7.2、Poppler 25.02.0 实测 30 页中 5 页与整稿对应页一致。子进程使用独立临时目录。见 `test_preview.py`。
- [x] ~~只看局部也整稿转图~~ [I#38313](https://api.github.com/repositories/965415649/issues/38313) [I#44583](https://api.github.com/repositories/965415649/issues/44583)。局部改字自动回读。指定离散页时只导出所选页，`OFFICE_RENDER=1` 时 `test_preview.py` 比对每页图像。
- [x] ~~复制编号格式仍共用计数定义~~ [I#40814](https://api.github.com/repositories/965415649/issues/40814)。`--like` 复制定义与实例，`--continue-from` 沿用原实例。见 `test_independent_list_and_explicit_continuation`。
- [x] ~~结构检查遗漏孤立批注，词汇表掩盖正文错误~~ [I#1733](https://api.github.com/repositories/1061953414/issues/1733) [PR#1734](https://api.github.com/repositories/1061953414/pulls/1734) [I#1880](https://api.github.com/repositories/1061953414/issues/1880)。分开核对正文与词汇表关系，反查正文锚点。清稿另查遗留批注。见 `test_interop.py`。
- [x] ~~页眉页脚忽略首尾空格保护~~ [I#1872](https://api.github.com/repositories/1061953414/issues/1872)。逐部件检查文字和删除文字，识别继承的 `xml:space`。见 `test_preservation_in_header_footer_and_inheritance`。
- [x] ~~缺少渲染组件时诊断不清~~ [I#2206](https://api.github.com/repositories/1061953414/issues/2206) [PR#2209](https://api.github.com/repositories/1061953414/pulls/2209) [I#40516](https://api.github.com/repositories/965415649/issues/40516) [I#51566](https://api.github.com/repositories/965415649/issues/51566)。区分 Writer、Poppler 与导出失败，见 `test_missing_dependencies_and_failed_conversion`。

## 已有防护

- [x] ~~分节后合稿叠加分页~~ [PR#2081](https://api.github.com/repositories/1061953414/pulls/2081)。有下一页分节符时直接追加正文，不删手动分页。启用渲染后，`test_append_after_next_page_section` 分别确认正常合稿 2 页、保留指定空白页 3 页。
- [x] ~~同名关系 ID 导致合稿后链接改指~~ [I#65399](https://api.github.com/repositories/965415649/issues/65399)。合并正文和脚注后分别解析目标地址，见 `test_compose_notes_hyperlinks_and_numbering`。
- [x] ~~批注路径、扩展类型、命名空间和回复锚点错误~~ [I#53077](https://api.github.com/repositories/965415649/issues/53077) [I#2012](https://api.github.com/repositories/1061953414/issues/2012) [I#1821](https://api.github.com/repositories/1061953414/issues/1821) [PR#1824](https://api.github.com/repositories/1061953414/pulls/1824)。按关系定位，回读父子引用和扩展类型。见 `test_interop.py`、`test_review_thread_integrity`。
- [x] ~~无主文档关系部件时新增批注失联~~ [I#1770](https://api.github.com/repositories/1061953414/issues/1770) [PR#1790](https://api.github.com/repositories/1061953414/pulls/1790)。最小文档新建关系并重开，见 `test_insert_comment_when_document_has_no_relationship_part`。
- [x] ~~未跟踪的制表符、换行通过审阅~~ [I#2014](https://api.github.com/repositories/1061953414/issues/2014) [PR#2016](https://api.github.com/repositories/1061953414/pulls/2016)。见 `test_untracked_breaks_and_tabs`。
- [x] ~~新增修订使用固定编号或错误删除标记~~ [I#489](https://api.github.com/repositories/1061953414/issues/489) [PR#541](https://api.github.com/repositories/1061953414/pulls/541)。按部件分配编号，回读修订并验证可撤销，见 `test_local_edits.py`。
- [x] ~~脚注分隔项混入正文引用~~ [I#570](https://api.github.com/repositories/1061953414/issues/570) [PR#1576](https://api.github.com/repositories/1061953414/pulls/1576)。见 `test_special_note_separators_and_user_notes`。
- [x] ~~合并文字丢失命名空间或改写空格~~ [I#2018](https://api.github.com/repositories/1061953414/issues/2018) [PR#2031](https://api.github.com/repositories/1061953414/pulls/2031) [I#12](https://api.github.com/repositories/1061953414/issues/12) [PR#1573](https://api.github.com/repositories/1061953414/pulls/1573)。`revisions.coalesce` 仅合并同格式普通文字，`package_io.dump` 不重排 XML。
- [x] ~~非标准扩展名缺少内容类型仍放行~~ [I#1862](https://api.github.com/repositories/1061953414/issues/1862)。`validate.audit` 遍历所有包部件，核对默认类型与逐件声明。
- [x] ~~默认空白稿缩放字段缺失~~ [I#2300](https://api.github.com/repositories/1061953414/issues/2300) [PR#2301](https://api.github.com/repositories/1061953414/pulls/2301)。新稿指引要求补齐百分比，`test_docx.defaults` 构造合规稿。既有稿仅在启用 `--schemas` 时报告，不改视图。
- [x] ~~目录无缓存文本或跳转锚点重复~~ [I#1002](https://api.github.com/repositories/1061953414/issues/1002) [PR#1003](https://api.github.com/repositories/1061953414/pulls/1003)。写入标题、书签和页码域，见 `test_contents_bookmarks_and_page_references`。页码须刷新，未验第三方导入。
- [x] ~~模板无法进入审阅流程~~ [I#2001](https://api.github.com/repositories/1061953414/issues/2001) [PR#2022](https://api.github.com/repositories/1061953414/pulls/2022)。先将 DOTX 转 DOCX 副本，再处理修订。见 `test_template_copy_into_tracked_review`。
- [x] ~~依赖或 XML 编码随主机变化~~ [I#1461](https://api.github.com/repositories/1061953414/issues/1461) [PR#1659](https://api.github.com/repositories/1061953414/pulls/1659) [I#712](https://api.github.com/repositories/1061953414/issues/712) [I#1938](https://api.github.com/repositories/1061953414/issues/1938) [PR#1845](https://api.github.com/repositories/1061953414/pulls/1845)。锁定 Python 依赖，按字节解析 XML，命令启用 UTF-8。

## 不适用或不采纳

- [x] ~~接受修订依赖宏，超时仍报成功~~ [I#1866](https://api.github.com/repositories/1061953414/issues/1866) [PR#1792](https://api.github.com/repositories/1061953414/pulls/1792) [PR#1848](https://api.github.com/repositories/1061953414/pulls/1848)。直接处理 XML，不调用办公软件宏。复杂修订仍交给原生审阅。
- [x] ~~外部差异程序按本机编码解码~~ [I#1707](https://api.github.com/repositories/1061953414/issues/1707) [PR#1726](https://api.github.com/repositories/1061953414/pulls/1726)。`history.compare` 在进程内核对修订。
- [x] ~~强制标题标点覆盖模板~~ [I#45288](https://api.github.com/repositories/965415649/issues/45288)。保留模板和用户指定格式，不设统一标点规则。
- [x] ~~宿主沙箱、预览界面与自动触发策略~~ [PR#22416](https://api.github.com/repositories/965415649/pulls/22416) [I#66843](https://api.github.com/repositories/965415649/issues/66843) [I#675](https://api.github.com/repositories/1061953414/issues/675)。属于运行环境或用户偏好，技能不改配置。
- [x] ~~引入额外的修订工具~~ [PR#423](https://api.github.com/repositories/1172963839/pulls/423)。本地已有文字增删、接受及拒绝修订，见 `test_reversible_changes_and_final_view_search`。

复核只重跑相关最小样例。涉及 Word 显示或重存的项目须有原生记录后再勾选。
