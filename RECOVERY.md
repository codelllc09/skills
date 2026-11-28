# 恢复

镜像 `~/backups/skills.git`（post-commit 自动 sync，只增不删）；远端 origin。

## 从镜像恢复（本地仓损坏或误删）
    git clone ~/backups/skills.git /tmp/recover            # 默认分支即最新
    git -C ~/backups/skills.git for-each-ref refs/snapshots   # 历史快照，按需 checkout

## 从远端恢复
    gh repo clone codelllc09/skills

## 自检
    tools/mirror.sh status    # 镜像是否覆盖 HEAD
    ls -l tools/hooks         # 钩子须可执行，git 对不可执行钩子静默跳过
