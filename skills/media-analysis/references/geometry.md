# 边缘拟合与透视校正

输入图片或视频。`--time` 取不早于指定秒数的首帧。坐标均为显示帧的原始像素，`--roi` 限定可用区域。先在帧页上估计端点。

```bash
python3 "<skill>/scripts/run.py" geometry in.mp4 --time 1 --line "110,75;420,90" --edge-radius 5 --out work/edge
python3 "<skill>/scripts/run.py" geometry in.mp4 --time 1 --quad "110,75;420,90;450,320;90,310" --edge-radius 5 --size 640,480 --track work/observed.csv --out work/plane
```

- 直线模式沿法向找梯度峰，稳健拟合后输出 JSON 端点、样本数、内点数和残差。搜索半径单位为像素，`--contrast` 是相隔两像素的最小灰度差。弱边或多个平行边可能误配，检查端点位置和支持范围。
- 四角按左上、右上、右下、左下顺序。默认直接使用给定坐标，指定正半径时对四边拟合求交。用已知平面宽高比选 `--size 宽,高`。输出校正帧 PNG 和含双向变换矩阵的 JSON，校正后坐标单位仍为像素。
- 仅固定机位、同一平面可复用矩阵。`--track` 可选，输入原图坐标跟踪 CSV，输出保留帧号、时间、可选点号和有效性。无效点及平面外点标记为 `ok=0`。用 [motion_trace.py](motion.md) 重新计算速度。相机移动、表面弯曲或目标离开平面时，该映射失效。
