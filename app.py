"""Import tutoring notes and generate a weekly report with SQLite."""
import argparse
import csv
import io
import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

COLUMNS = ("date", "student", "subject", "topic", "status", "next_step")
STATUSES = ("已掌握", "需巩固")
MAX_BODY = 128 * 1024


def parse_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("日期格式应为 YYYY-MM-DD")
    return parsed


def import_csv(database, content):
    reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
    if reader.fieldnames is None or tuple(reader.fieldnames) != COLUMNS:
        raise ValueError("CSV 表头应为 " + ",".join(COLUMNS))
    records = []
    for row in reader:
        line = reader.line_num
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"第 {line} 行列数不正确")
        values = tuple(row[field].strip() for field in COLUMNS)
        session_date, student, subject, topic, status, next_step = values
        try:
            parse_date(session_date)
        except ValueError as error:
            raise ValueError(f"第 {line} 行日期无效") from error
        if not all((student, subject, topic, next_step)) or status not in STATUSES:
            raise ValueError(f"第 {line} 行有空字段或无效的掌握情况")
        records.append(values)
    if not records:
        raise ValueError("CSV 缺少数据行")
    with closing(connect(database)) as connection, connection:
        connection.executemany("""
            INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_date, student, subject, topic)
            DO UPDATE SET status = excluded.status, next_step = excluded.next_step
        """, records)
    return {"processed": len(records)}


def connect(database):
    connection = sqlite3.connect(database)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_date TEXT NOT NULL, student TEXT NOT NULL, subject TEXT NOT NULL,
            topic TEXT NOT NULL, status TEXT NOT NULL, next_step TEXT NOT NULL,
            PRIMARY KEY (session_date, student, subject, topic)
        )
    """)
    return connection


def weekly_report(database, student, week_of):
    student = student.strip()
    if not student:
        raise ValueError("请输入学生代号")
    selected = parse_date(week_of)
    monday = selected - timedelta(days=selected.weekday())
    sunday = monday + timedelta(days=6)
    start, end = monday.isoformat(), sunday.isoformat()
    with closing(connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("""
            SELECT session_date AS date, subject, topic, status, next_step
            FROM sessions WHERE student = ? AND session_date BETWEEN ? AND ?
            ORDER BY session_date, subject, topic
        """, (student, start, end)).fetchall()
    entries = [dict(row) for row in rows]
    return {
        "student": student, "start": start, "end": end, "total": len(entries),
        "mastered": sum(row["status"] == "已掌握" for row in entries),
        "review": sum(row["status"] == "需巩固" for row in entries),
        "entries": entries,
    }


def markdown(report):
    lines = [
        f"# 家教课后周报 · {report['student']}",
        "",
        f"{report['start']} 至 {report['end']}",
        "",
        f"专题记录 {report['total']} 条，已掌握 {report['mastered']} 条，需巩固 {report['review']} 条。",
    ]
    for status in STATUSES:
        lines.extend(("", f"## {status}", ""))
        entries = [row for row in report["entries"] if row["status"] == status]
        lines.extend(
            f"- {row['date']} · {row['subject']} · {row['topic']}。下一步：{row['next_step']}"
            for row in entries
        )
        if not entries:
            lines.append("本周暂无此类记录。")
    return "\n".join(lines) + "\n"


def serve(database, port):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            request = urlsplit(self.path)
            if request.path == "/health":
                self.send_json(200, {"status": "ok"})
                return
            if request.path != "/api/report":
                self.send_json(404, {"error": "接口不存在"})
                return
            query = parse_qs(request.query)
            try:
                report = weekly_report(database, query["student"][0], query["week_of"][0])
            except KeyError:
                self.send_json(400, {"error": "需要 student 和 week_of 参数"})
            except (ValueError, OverflowError) as error:
                self.send_json(400, {"error": str(error)})
            else:
                self.send_json(200, {**report, "markdown": markdown(report)})

        def do_POST(self):
            if urlsplit(self.path).path != "/api/import":
                self.send_json(404, {"error": "接口不存在"})
                return
            if self.headers.get_content_type() != "text/csv":
                self.send_json(415, {"error": "Content-Type 应为 text/csv"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    self.send_json(413, {"error": "CSV 必须在 1 至 131072 字节之间"})
                    return
                result = import_csv(database, self.rfile.read(length).decode("utf-8-sig"))
            except (ValueError, csv.Error) as error:
                self.send_json(400, {"error": str(error)})
            else:
                self.send_json(200, result)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"API 已启动 http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("tutoring.db"))
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import")
    importer.add_argument("file", type=Path)
    reporter = commands.add_parser("report")
    reporter.add_argument("--student", required=True)
    reporter.add_argument("--week-of", required=True)
    reporter.add_argument("--output", type=Path)
    api = commands.add_parser("serve")
    api.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.command == "import":
            result = import_csv(args.db, args.file.read_text(encoding="utf-8-sig"))
            print(f"已处理 {result['processed']} 条记录")
        elif args.command == "report":
            text = markdown(weekly_report(args.db, args.student, args.week_of))
            if args.output:
                args.output.write_text(text, encoding="utf-8")
            else:
                print(text, end="")
        else:
            serve(args.db, args.port)
    except (OSError, ValueError, OverflowError, csv.Error, sqlite3.Error) as error:
        parser.exit(1, f"错误：{error}\n")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
