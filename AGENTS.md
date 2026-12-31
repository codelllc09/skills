# 给在本仓库工作的 agent

- 布局：`skills/<name>/SKILL.md` + 附件（scripts/ tests/），扁平，不建分类目录
- frontmatter 必填 `name`、`description`；自建加 `license`；`name` 与目录名一致
- skill 内引用附件一律相对路径，禁止写死安装位置（pi 会告知 skill 所在目录）
- 隐私：真实主机名、IP、密钥路径、`~/.config` 下文件一律不入库
- 本地只测本次改动：`npm run check` 覆盖暂存、未暂存、未跟踪；混有其他改动时用 `npm run check -- <路径...>` 限定。预览加 `--dry-run`，如 `npm run check -- --dry-run skills/pdf`
- 缺依赖或根锁文件变更才跑 `npm ci`。新增测试同步维护 `scripts/check-changed.mjs`。全仓回归交给 CI；手动全量校验 frontmatter 和 Node 测试用 `npm run check:all`
- 本地试装：`npx skills add ~/Work/skills -g -a pi -s <name>`（CLI 支持本地路径）
- 发布：整仓 tag；首推经 git-guard 门禁
- `install.sh` 按 `skills.yaml` 装；新增第三方件在 yaml 加条目（npx / sparse / clone 三种源），不在脚本里写死
