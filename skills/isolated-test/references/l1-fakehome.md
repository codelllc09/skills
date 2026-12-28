# L1 · 可信配置实验

仅用于遵循 HOME 或 XDG 路径的可信程序。进程、网络、绝对路径和文件权限沿用宿主。程序可从用户数据库重新找回原目录。要排除宿主文件、单实例、后台服务或网络干扰，改选 L2。

在干净项目目录运行。启动器将工作目录切到新建空目录，按参数传入所需的绝对路径。修改前先复制合成输入，留意链接和硬编码路径。禁止运行需提权、会修改系统或接管真实桌面的安装器。

```bash
bash "$S/scripts/check-deps.sh" --tier L1 &&
bash "$S/scripts/run-l1.sh" --json -- bash -euc '
  test "$HOME" != "$TMPDIR"
  printf "synthetic\n" > "$XDG_CONFIG_HOME/config"
  grep -Fx synthetic "$XDG_CONFIG_HOME/config"
'
```

不读取登录脚本。默认清空代理，按需传 `--inherit-proxy`。支持与 [L2](l2-bwrap.md) 相同的 `--out`、`--keep`、`--timeout`、`--cpus` 和 `--max-file-mib`。正常收尾处理本次遗留子进程。L1 无独立 PID 空间，启动器被强杀后不能保证收回脱离的进程，避免运行守护服务。
