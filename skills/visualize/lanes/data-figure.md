# 车道：数据图 / 统计图（Python）

适用：有真实数据（文件、表、查询结果）要出静态图；论文、报告、打印（矢量、精确尺寸）；统计图形（分布、箱线/小提琴、回归拟合加置信带、相关矩阵、误差棒、分面网格）；随手看一眼数据。要浏览器交互（hover、筛选、模拟）→ `interactive.md`；无数据的结构或概念图 → `mermaid.md`。

## 工具

| 用途 | 包 |
|---|---|
| 基础绘图、出版级输出 | matplotlib（中央环境已装） |
| 统计图语法 | seaborn |
| 数据读取、清洗、聚合 | pandas |
| 拟合、分布、检验 | numpy、scipy（已装）；statsmodels 按需 |

不用 plotly、bokeh、altair：交互归 interactive 车道，避免两套视觉体系。

## 解释器与依赖

- 解释器按 `$PI_VIS_PY` → `~/.virtualenvs/main/bin/python`（Windows：`Scripts/python.exe`）→ `python3`/`python` 选
- 依赖清单：`<skill-dir>/lanes/data-figure-requirements.txt`。缺包就装，不用 pip，不绕（Windows 把 `-p` 换成实际解释器）：
  `uv pip install -p ~/.virtualenvs/main/bin/python -r <skill-dir>/lanes/data-figure-requirements.txt`
- parquet 需 pyarrow（未装），先转 CSV 或按需装

## 标准头部

```python
import os, logging, warnings
import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager as fm
import matplotlib.pyplot as plt
class _FontGuard(logging.Handler):                 # findfont 走 logging：字体族不存在即失败
    def emit(self, r):
        if "not found" in r.getMessage(): raise RuntimeError(r.getMessage())
logging.getLogger("matplotlib.font_manager").addHandler(_FontGuard())
warnings.filterwarnings("error", message="Glyph")      # 缺字警告即失败
_font = os.path.expanduser("~/.local/share/fonts/NotoSansCJKsc-Regular.otf")
if not os.path.exists(_font) and os.environ.get("WINDIR"):
    _font = os.path.expandvars(r"%WINDIR%\Fonts\NotoSansCJKsc-Regular.otf")
fm.fontManager.addfont(_font)
plt.rcParams.update({"font.family": ["Open Sans", "Noto Sans CJK SC"], "axes.unicode_minus": False})
```

- 字体按全局规则：西文 Open Sans（matplotlib 可见，300–800 全字重），中文 Noto Sans CJK SC；列表形式按字形回退。Inter 不在 matplotlib 字体库里，Noto Sans 只有 400 字重，都不选
- 中文字体必须显式 `addfont`：自动扫描只会落到可变字体的 Thin 字重（100）并报 findfont 警告；显式加载后字重 400。中文粗体暂不可用（只有静态 Regular，findfont 会提示字重回退到 400，可接受），用字号或颜色区分；需要时补装 `NotoSansCJKsc-Bold.otf` 到 `~/.local/share/fonts/` 并同样 addfont。字体文件不存在时，Linux 用 `fc-list :lang=zh file style | grep -i regular` 找一个替换，Windows 看 `C:\Windows\Fonts`
- 用 seaborn 时 `sns.set_theme()` 放最前，之后再设中文字体，否则被覆盖
- 尺寸：看一眼 `figsize=(6, 4)`、`dpi=150`；出版 单栏 `(3.5, 2.6)`、双栏 `(7.16, 4)`、`dpi=300`，并 `layout="constrained"`
- 标题、轴标签、图例用用户的语言；刻度数字不混排

## 产物与落盘

- 看一眼出 PNG；进文档按需另存 PDF 或 SVG（`savefig` 换扩展名）
- `.py` 与图同目录同名，脚本即配方；数据来源写在脚本头注释
- 位置按全局规则

## 验证

- 跑完 `read` 出图检查：轴标签与图例不重叠、中文显示正常、负号正常、无裁切
- 没看过图不写「已验证」
