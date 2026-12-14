# 报告模板

```markdown
## 隔离验证：<任务>

- 档位：L2 bwrap（`bwrap 0.11.0`）
- 后端：<镜像 / VM 名 / 命令>
- 断言（含 `RESULT=PASS tier=...`）：
  ```
  home=$SB/box  home_entries=0  workspace=present
  egress=blocked  bwrap=...  pid1=bwrap
  ```
- 执行：<命令 / 脚本，产物路径>
- 结果：<通过 / 失败 + 关键数字>
- 限制：<未覆盖项、性能代表性、网络策略>
- 清理：<临时目录 / 容器 / 快照已删>
```

Windows 原生：整机写 `platform=windows env=vm|hyperv|windows-sandbox`（L4 流程）；Sandboxie-Plus 或未隔离写 `platform=windows env=windows-host` 并注明。详见 [platform-windows.md](platform-windows.md)。

## 判定

- 缺档位或缺断言 → 不算完成。
- 后端降级或组件缺失 → 结论只能是“未完成隔离验证”，不能写“已验证”。
