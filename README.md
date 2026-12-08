# 家教课后周报生成器

家教每节课记下一行专题记录，周末按学生和自然周生成 Markdown 周报。样例全部为虚构数据。

## 在 Mac 或 Windows 运行

需要 Python 3.9+，无需第三方包。在解压后的目录运行。Windows 可将下方的 `python3` 换成 `py -3`。

```sh
python3 app.py import examples/sessions.csv
python3 app.py report --student S01 --week-of 2026-12-09 --output report.md
python3 app.py serve
```

样例周报有 4 条记录，其中 2 条已掌握，2 条需巩固。传入该周任意一天都会查询同一个周一至周日。在同一天、同一学生、同一科目下重导同名专题，会更新掌握情况和下一步。若同日确有两条独立同名专题，可用不同专题名称区分。

## HTTP API 与数据流

| 方法和路径 | 输入 | 输出 |
| --- | --- | --- |
| GET /health | 无 | 服务状态 |
| POST /api/import | UTF-8 的 CSV，`Content-Type: text/csv` | 处理行数 |
| GET /api/report | `student`、`week_of` 查询参数 | 统计、原始记录、Markdown |

```sh
curl -X POST -H 'Content-Type: text/csv' --data-binary @examples/sessions.csv http://127.0.0.1:8765/api/import
curl 'http://127.0.0.1:8765/api/report?student=S01&week_of=2026-12-09'
```

CSV → 字段与日期校验 → SQLite 批量写入 → 周范围查询 → JSON 与 Markdown。整份 CSV 校验通过后才写入，重复导入不会叠加同一条记录。API 仅监听本机，适合学习和本地工作流调用。

## 演示与作品集

- 双击 `docs/index.html` 可离线查看两份由后端生成的虚构示例周报。
- [技术博客初稿](docs/technical-article.md) 记录了避免周报重复统计的做法。
- 后续迭代计划：先用 n8n 调用本地 API，再增加可选的 AI 周报草稿。
- 公开演示只携带示例。真实 CSV、SQLite 数据库及真实周报应存入 `private/` 并留在本机。
