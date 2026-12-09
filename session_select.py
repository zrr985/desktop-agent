import argparse
import sqlite3
from pathlib import Path

# 数据库和这个脚本放在同一个目录
db_path = Path(__file__).with_name("session_practice.sqlite3")

# 模拟聊天列表。用户看到标题，程序保留对应的会话 ID
sessions = {
    "导航实验": "A",
    "算法对比": "B",
}

parser = argparse.ArgumentParser(description="选择会话，记录消息或与模型对话")
parser.add_argument("--ask", action="store_true", help="把当前会话历史和新问题发送给千问")
args = parser.parse_args()

client = None
if args.ask:
    from openai import APIError, OpenAI
    from app.core.config import MODEL_NAME, load_client_config

    try:
        client = OpenAI(**load_client_config())
    except ValueError as error:
        parser.exit(1, f"配置错误：{error}\n")

db = sqlite3.connect(db_path)

while True:
    print("\n可打开的会话：", "、".join(sessions))
    title = input("输入聊天标题，或输入 exit 退出：").strip()

    if title == "exit":
        break

    current_session_id = sessions.get(title)
    if current_session_id is None:
        print("没有找到这个聊天标题，请重新输入。")
        continue

    rows = db.execute(
        "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id",
        (current_session_id,),
    ).fetchall()

    for role, content in rows:
        print(f"{role}：{content}")

    prompt = "向千问提问" if args.ask else "写一条新消息"
    message = input(f"{prompt}，直接回车返回聊天列表：").strip()
    if not message:
        continue

    new_rows = [(current_session_id, "user", message)]
    if client is not None:
        messages = [{"role": "system", "content": "请根据当前会话历史，简洁、准确地回答。"}]
        for role, content in rows:
            messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": message})

        try:
            response = client.chat.completions.create(
                model=MODEL_NAME, messages=messages,
            )
        except APIError as error:
            print(f"请求失败（{type(error).__name__}），本轮未保存。")
            continue
        choice = response.choices[0]
        answer = choice.message.content
        if choice.finish_reason != "stop" or not answer or not answer.strip():
            print("未收到完整的文本回答，本轮未保存。")
            continue
        new_rows.append((current_session_id, "assistant", answer))

    with db:
        db.executemany(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            new_rows,
        )
    if client is not None:
        print(f"assistant：{answer}")
    print("已保存到当前会话。")

db.close()
