"""用同一个问题观察裁剪前后的模型输入。"""

import argparse

from app.core.config import MODEL_NAME, load_client_config


HISTORY = [
    ("我的实验编号是 NAV-048。", "收到，我记下了编号。"),
    ("本次报告用中文。", "好的。"),
    ("结论写在第一段。", "好的，我会先写结论。"),
]
QUESTION = "我之前告诉你的实验编号是什么？"


def find_old_message(question, older_turns):
    # 本练习只识别“实验编号”，从近到远取第一条匹配的用户消息。
    keyword = "实验编号"
    if keyword in question:
        for user_text, _ in reversed(older_turns):
            if keyword in user_text:
                return user_text
    return None


def build_messages(turns, recalled=None):
    messages = [{"role": "system", "content": "根据会话历史回答。只回复编号，如果历史中没有编号，就回复“资料不足”。"}]
    if recalled is not None:
        messages.append({"role": "user", "content": recalled})
    for question, answer in turns:
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})
    messages.append({"role": "user", "content": QUESTION})
    return messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-summary", action="store_true", help="比较两份手写历史摘要")
    parser.add_argument("--ask", action="store_true", help="分别调用千问，打印回答和输入 Token")
    args = parser.parse_args()
    client = None
    if args.ask:
        from openai import APIError, OpenAI

        try:
            client = OpenAI(**load_client_config())
        except ValueError as error:
            parser.exit(1, f"配置错误：{error}\n")

    recent = HISTORY[-1:]
    if args.compare_summary:
        # 压缩最近一轮之前的两轮历史。两份摘要只在是否保留编号上不同。
        cases = [
            ("摘要保留编号", recent, "历史摘要：实验编号为 NAV-048，报告用中文。"),
            ("摘要遗漏编号", recent, "历史摘要：报告用中文。"),
        ]
    else:
        recalled = find_old_message(QUESTION, HISTORY[:-1])
        cases = [
            ("完整历史", HISTORY, None),
            ("只保留最近一轮", recent, None),
            ("最近一轮 + 按需取回", recent, recalled),
        ]
    for label, turns, extra in cases:
        messages = build_messages(turns, extra)
        print(f"\n{label} · {len(messages)} 条消息")
        if extra is not None and not args.compare_summary:
            print("  从旧历史取回：", extra)
        for message in messages:
            print(f"  {message['role']}：{message['content']}")
        if client is not None:
            try:
                response = client.chat.completions.create(model=MODEL_NAME, messages=messages)
            except APIError as error:
                print(f"请求失败（{type(error).__name__}）")
                continue
            print("千问回答：", response.choices[0].message.content)
            print("输入 Token：", response.usage.prompt_tokens if response.usage else "接口未提供")


if __name__ == "__main__":
    main()
