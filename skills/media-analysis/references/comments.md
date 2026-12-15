# B 站评论

支持视频完整链接、BV 号或 av 号。每次只取一页，写入新 JSON 文件。

```bash
python3 "<skill>/scripts/run.py" comments "$url" --out work/comments.json
python3 "<skill>/scripts/run.py" comments "$url" --newest --page 2 --out work/new-2.json
python3 "<skill>/scripts/run.py" comments "$url" --root "$id" --out work/replies.json
```

- 默认取平台排序的主评论，`--newest` 请求按时间排序。`reply_previews` 仅为预览。用主评论的 `id` 传给 `--root` 分页读取楼中楼，按 `id` 去重，用 `parent_id` 关联。时间戳为 Unix 秒。
- `comment_count` 是视频标注的评论总数，`reported_count` 是当前接口报告的总数，`fetched_count` 是本页实际条数，`preview_count` 单计预览。单页不能代表全体评论。
- 默认匿名，可能只返回预览或空页。`limited_visibility_possible` 表示可能受限。`--network-config` 默认只启用 HTTP(S) 代理。用户在当前对话明确许可后，按[授权规则](../SKILL.md#先限定范围)加 `--allow-cookies` 才能使用 Cookie。
