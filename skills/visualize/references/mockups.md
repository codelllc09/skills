# UI 原型與設計調整

只驗證設定、選項與輸入流程時優先用 `--kind form`。下例描述共用狀態的輸出選項。設計外觀時用下方自訂樣式與設計控件。

```js
{title:"匯出", variants:["基本","詳細"],
 fields:{kind:{label:"格式",options:["SVG","PNG"],hint:"向量或點陣"},
 scale:{label:"倍率",options:["1×","2×"],disabled:s=>s.kind==="SVG",reason:"只用於點陣"}},
 summary:s=>s.kind==="SVG"?s.kind:s.kind+" · "+s.scale,
 action:["預覽",s=>"已選 "+s.kind]}
```

常用欄位有 value、type、label、placeholder、hint、hidden、disabled、reason。文字或條件可用 (s,版面下標)=>值。action 為 [按鈕名,回饋文字或函式,禁用條件]，多個按鈕用 actions 陣列。使用者指定產品風格時自訂樣式。

## 修改原型

先讀使用者提供的原稿、截圖或指定檔案，保留已選方案、內容與操作。複製原稿後只改相關樣式或事件。比較間距與對齊時使用相同字體、文字與視窗尺寸，兩版共用資料。必要時加可關閉的對齊線。窄螢幕可同寬上下排。驗收鍵盤、觸控與修改前就有的操作。

## 自繪原型

- 单款设计也按下方「设计控件」提供调参。有实质不同的备选时可主动提供多款，按「变体轮播」组织。原型内的操作保持本地。
- 使用对话中的产品、平台和指定原稿，避免搜索无关文件。匹配产品的 chrome、导航、排版、颜色与内容；拿不到设计时按平台与需求推断。
- **mockup 内部绝不用可视化运行时类/变量**（如 `--card`、`--font-size-base`、`.card`、`.btn`）；定义根作用域的产品专用颜色、字体、表面与控件。只有外层预览面可用运行时 token。
- 让周边对话表面保持透明（或 `.viz-dotted-background` 点阵预览底）；产品窗口、卡片、菜单、弹层用不透明背景；叠层盖在产品内容上。
- 跟随宿主亮/暗外观：产品专用颜色用 `light-dark(<light>, <dark>)`，除非要求固定主题。
- **内嵌 mockup**：把组件、对话框、小功能或移动屏框成紧凑产品面；外层预览区/轮播根加 `.viz-dotted-background`（仅预览面，产品 UI 内不用）。
- **整页 mockup**：桌面窗口、应用外壳或整页全宽渲染，不加额外的可视化卡片。
- 应用级导航/选择器放应用 chrome，局部控件放组件内；单选项不显示选择器；展示真实状态，不编造仪表盘、填充卡片或超大图标。

## 变体轮播

- 一次只显示一个完整设计；各设计在布局与交互上要有实质不同，不只是换色；用户明确要求并排比较时才并排。
- 用一个 `.viz-carousel` 根（带 `aria-label`），直接子级每个设计一个 `section[data-variant]`，`data-variant` 用唯一短名称；只显示第一个，其余 `hidden`。
- 运行时生成上一/下一按钮、计数与命名选择器，切换时保留各变体 DOM 与本地状态；**不要写轮播 JS、导航标记或 CSS**。
- 轮播放在产品样式之外；产品专用样式放各变体内。轮播底部会预留控件空间；各变体给相同响应式高度（按最高设计）避免切换跳动；窄屏增高或重排，不能裁切。
- 名称不带数字/序号前缀（用 `Compact` 而不是 `01 · Compact`）；轮播本身已显示计数；不要在新变体可见时主动播报反馈或触发动画/音频。
- 其他语言在根上设 `data-previous-label` / `data-next-label`；计数和名称自动更新；导航是本地交互，不持久化、不提交给模型。

```html
<div class="viz-carousel" aria-label="音乐播放器设计">
  <section data-variant="Minimal" aria-label="极简播放器">
    <!-- 完整可交互播放器，产品专用样式 -->
  </section>
  <section data-variant="Editorial" aria-label="杂志式播放器" hidden>
    <!-- 布局与交互不同的另一设计 -->
  </section>
  <section data-variant="Studio" aria-label="工作室播放器" hidden>
    <!-- 第三个设计 -->
  </section>
</div>
```

## 设计控件（Tweak）

- 设计探索默认提供调参。选少量能直接看出差异的属性，如分页留白、图例位置、连线粗细。尊重已确定的要求，原稿和固定成品不加。
- 分析趋势时在图旁切换指标，设计图表样式时用 `Tweak` 试线宽、标记等。筛选、播放与试算输入留在内容旁。
- 切换指标、筛选、调整或重置外观时保留手选日期。共用时间轴的 `Viz.line` 用 `onSelect` 记录下标，重绘传 `index: selectedIndex ?? peak?.i`。峰值单独重算。
- 右上角「调整设计」默认收起。宽屏靠右，窄屏靠下。点按或 Tab 到另一组控件，预览跟随该组件。长组件可用 `data-tweak-target` 指定预览区。打印和 PNG 仅保留作品效果。

先渲染初始状态，再检查 `globalThis.Tweak` 并绑定控件。缺少运行时也能预览。

```js
const state = { radius: 18, accent: "#7c3aed", outline: true };
const player = document.getElementById("music-player");

function render() {
  player.style.borderRadius = `${state.radius}px`;
  player.style.backgroundColor = state.accent;
  player.style.outline = state.outline ? "1px solid currentColor" : "none";
}
render();

if (globalThis.Tweak) {
  const tweak = new Tweak({ container: player, onChange: render });
  tweak.addSlider(state, "radius", { label: "圆角", min: 0, max: 40, unit: "px", reference: "player.radius" });
  tweak.addColorPicker(state, "accent", { label: "底色", reference: "player.backgroundColor" });
  tweak.addToggle(state, "outline", { label: "显示描边" });
}
```

- 给每个组件一个有描述性的 `aria-label` 作为分组标题；每个独立可编辑元素各用一个 `Tweak` 实例；保持注册的元素存活，在 `onChange` 更新其样式/后代而不是替换它。
- `.viz-carousel` 和 `.viz-compare` 各方案用独立状态对象，`container` 指向方案内的组件。只显示当前方案的控件，切换保留修改。原稿可单独放一页，无需绑定。
- 共享参数绑在方案外，在 `onChange` 更新相关组件。各方案与共享设置分开重置。「预览原始」临时查看当前方案和共享参数的初值。再次点击、按 Esc、切换或关闭均恢复修改。
- API：
  - `addSlider(object, property, { min, max, step = 1, unit?, label?, reference? })` 绑定数字；`unit` 是标签里的显示单位，不进数值。
  - `addColorPicker(object, property, { label?, reference? })` 绑定 `#rrggbb` 字符串。
  - `addToggle(object, property, { label?, reference? })` 绑定布尔。
  - `addSelect(object, property, { options, label?, reference? })` 绑定字符串；options 可为字符串或 `{ label, value }`。
- helper 在调 `onChange` 前更新对象属性（重置与原预览也一样）；`onChange` 必须是本地确定性渲染函数，不做网络写入或不可逆动作；初始值就是当前 mock 状态。
- 每个组件最多 12 个控件，每个 select 最多 12 个选项。可选 `reference` 标明变量或状态属性，限字母、数字和 `_ - . / : @ $ #`。滑杆可直接输入数值，颜色可填六位 HEX。
- 有生效条件的控件加 `when` 和 `hint`。例如删除线用 `{ label: "已读删除线", when: () => items.some(isRead), hint: "先将一篇文章标为已读" }`。不满足时禁用并保留原值。点击或表单操作后自动检查，脚本异步更新后调用 `tweak.refresh()`。
- 移除组件前调用 `tweak.dispose()` 清理注册。

## 带回对话

「带回对话」生成可编辑草稿，列出当前选择、各方案与共享设置的改动和补充意见。独立页复制后粘贴。可点「本标签页暂存」在刷新后恢复调整和意见，再点清除暂存。默认关闭，浏览器禁止存储时不显示。

可选 Pi 交互模式（已测 1.12.0）。`S` 为 skill 目录，单次加载并预览可信的独立页。

```bash
pi -e "$S/scripts/pi-design.mjs" "/viz-design <HTML 路径>"
```

打开 Pi 显示的本机链接。只提供该页，禁用外部资源。点「放入 Pi」并在 Pi 确认后填入空白输入框，手动发送。用 `/viz-design stop` 关闭，切换预览、退出或 30 分钟后失效。

## 质量标准

- `--verify` 会逐组检查预览位置，试调并还原可用控件。条件未满足的控件标为跳过。用 `--test` 先进入生效状态再验证。窄屏无效的属性换掉或仅在有效尺寸提供。
- 显示真实状态而不是占位灰卡；按钮、输入用原生控件 + 产品风格；输入要有可见标签；错误/加载/空态真实可辨。
- 窄到 320px 重排；不横向溢出；文本不截断关键动作（截断时补 `title`/`data-tooltip` 说明，mockup 外部）。
- 亮/暗两套都检查对比度与不透明表面；不用假装饰边框、渐变堆叠、发光。
- 不伪造产品截图；要可检视的 UI 时用真实 HTML/CSS。
