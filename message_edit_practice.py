"""在内存中练习修改和删除指定会话的一条消息。"""

import sqlite3
from contextlib import closing


def show_messages(db):
    for row in db.execute("SELECT id, session_id, content FROM messages ORDER BY id"):
        print(*row, sep=" | ")


def main():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, content TEXT)")
        db.executemany("INSERT INTO messages VALUES (?, ?, ?)", [
            (1, "A", "报告用英文"),
            (2, "A", "稍后提醒我检查格式"),
            (3, "B", "报告用英文"),
        ])
        print("初始消息")
        show_messages(db)

        update = "UPDATE messages SET content = ? WHERE session_id = ? AND id = ?"
        changed = db.execute(update, ("报告用中文", "A", 1))
        print("\n修改 A 的第 1 号消息，影响行数：", changed.rowcount)
        show_messages(db)

        delete = "DELETE FROM messages WHERE session_id = ? AND id = ?"
        missed = db.execute(delete, ("B", 2))
        print("\n尝试删除 B 的第 2 号消息，影响行数：", missed.rowcount)
        removed = db.execute(delete, ("A", 2))
        print("删除 A 的第 2 号消息，影响行数：", removed.rowcount)
        show_messages(db)


if __name__ == "__main__":
    main()
