---
name: loupe
description: VLM 看不了（模型无视觉）或看不准（要精确 RGB/尺寸/坐标、逐字转写、表格）时用。对单张图片做本地像素统计与离线 OCR（RapidOCR PP-OCRv6）：尺寸、背景/墨色/强调色、分栏、墨水密度网格，以及按阅读顺序的逐字文本和表格。不用于理解图意。
license: MIT
---

# loupe

脚本在本 skill 目录下，路径相对本目录：

```bash
bash scripts/loupe <image>     # 文本报告，约 1–2 秒
```

- `--stats-only`：跳过 OCR，约 50 毫秒。
- `--json`：输出原始数据而非文本报告。
- `--tier v6-medium`：换更大的 OCR 模型，首次使用联网下载，慢 10 倍以上。
- `--no-retry`：默认档漏字时不自动换 `v6-medium` 重跑。

## 读报告

- `[stats]`：尺寸、明暗主题、估计文本行数、主色。
- `[structure]`：背景/墨色、鲜艳度、灰度、强调色、分栏数、行距规律、墨水连通域（数量、尺寸档、均匀性、偏侧）。
- `[grid WxH]`：`·░▒▓█` 为墨水密度，`≡` 为边缘纹理，`RGBYCM` 为饱和色格子。
- `[ocr]`：行按阅读顺序排列，带 `[@x1,y1→x2,y2]` 坐标；置信度低于 0.8 的行标 `⟨0.42⟩`；对齐的多盒行渲染为 markdown 表格。

报告只给客观测量，语义自行判断；与直接看图冲突时以图像为准。

已知局限：

- 全角标点可能被识别成半角。
- 被检测器合并成单盒的行进不了表格。
- `tier=v6-medium` 表示默认档漏字后自动换档重跑，可能多花 10–15 秒。

## 依赖

需要 Pillow、NumPy、RapidOCR。`scripts/loupe` 按 `$PI_LOUPE_PY` → `~/.virtualenvs/main/bin/python`（Windows：`Scripts/python.exe`）→ `python3`/`python`/`py` 选解释器。脚本报缺依赖时（Windows 把 `-p` 换成实际解释器）：

```bash
uv pip install -p ~/.virtualenvs/main/bin/python -r scripts/requirements.txt
```
