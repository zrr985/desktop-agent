"""模拟备注已提交、工具还没返回时出错，然后跨进程恢复。"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph


class NoteState(TypedDict):
    content: str
    action_id: str
    confirmed: bool


class SimulatedFailure(Exception):
    pass


def prepare(state: NoteState) -> dict:
    return {"action_id": str(uuid4())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "resume"])
    args = parser.parse_args()
    path = Path("reports/note-retry.sqlite3")
    path.parent.mkdir(exist_ok=True)
    config = {"configurable": {"thread_id": "note-retry-practice"}}

    def write_note(state: NoteState) -> dict:
        action_id = state["action_id"]
        print(f"[write_note] action_id = {action_id}")
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS notes (action_id TEXT PRIMARY KEY, content TEXT NOT NULL)")
                inserted = db.execute(
                    "INSERT INTO notes VALUES (?, ?) ON CONFLICT(action_id) DO NOTHING",
                    (action_id, state["content"]),
                ).rowcount
            count = db.execute("SELECT COUNT(*) FROM notes WHERE action_id = ?", (action_id,)).fetchone()[0]
        print(f"本次新增 {inserted} 条；该 action_id 的备注共 {count} 条")
        if args.action == "start":
            raise SimulatedFailure("备注已提交，工具还没返回结果")
        return {"confirmed": True}

    builder = StateGraph(NoteState)
    builder.add_sequence([prepare, write_note])
    builder.add_edge(START, "prepare")
    builder.add_edge("write_note", END)
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = builder.compile(checkpointer=saver)
        snapshot = graph.get_state(config)
        if args.action == "start" and snapshot.next:
            print("还有未完成的写入，请先运行 resume。")
            return
        if args.action == "resume" and not snapshot.next:
            print("没有待恢复的写入。")
            return
        initial = {"content": "下次先看复核结果", "action_id": "", "confirmed": False}
        try:
            graph.invoke(initial if args.action == "start" else None, config, durability="sync")
        except SimulatedFailure as error:
            print(f"[模拟故障] {error}")
        snapshot = graph.get_state(config)
        print("工具已确认 =", snapshot.values["confirmed"], "  next =", snapshot.next)


if __name__ == "__main__":
    main()
