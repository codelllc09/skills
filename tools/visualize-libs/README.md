# visualize 离线依赖

此目录仅供维护者使用。技能直接内嵌 `assets/vendor` 中需要的脚本，运行时不安装 npm 包。

在此目录运行 `npm ci --ignore-scripts` 和 `npm run check`，逐字核对三个发行包及其许可。升级时固定版本并更新锁文件，运行 `npm run build`，再跑仓库测试。Plot 复用单独的 D3。
