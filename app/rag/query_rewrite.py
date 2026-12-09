import re

TARGET_VALUE_QUERY = re.compile(
    r"(NAV-[0-9]+)\s*(?:"
    r"(?:原来|原本)?(?:计划|打算)(?:达到|做到)多少(?:比例|成功率)"
    r"|(?:一开始|最初)?定的达标线是多少"
    r")\s*[？?]?",
    re.IGNORECASE,
)

SINGLE_METRIC_QUERY = re.compile(
    r"(NAV-\d+)\s*(?:的\s*)?(目标成功率|实际成功率)"
    r"\s*(?:是)?\s*(?:多少|什么)\s*[？?]?",
    re.IGNORECASE,
)


def normalize_single_metric_query(question):
    """只压缩整句匹配的单指标问法，保留含限定条件的原句。"""
    match = SINGLE_METRIC_QUERY.fullmatch(question.strip())
    if match is None:
        return question

    experiment_id, metric = match.groups()
    return f"{experiment_id.upper()} {metric}"


def rewrite_retrieval_query(question):
    match = TARGET_VALUE_QUERY.fullmatch(question.strip())
    if match is None:
        return question

    experiment_id = match.group(1).upper()
    return f"{experiment_id} 的目标成功率是多少？"


if __name__ == "__main__":
    questions = [
        "NAV-048 原来计划达到多少比例？",
        "NAV-048 一开始定的达标线是多少？",
        "nav-051 原本打算做到多少比例?",
        "NAV-051 达到 85% 的目标了吗？",
        "NAV-048 复核后的实际成功率是多少？",
        "NAV-048 计划达到多少比例，最后有没有达标？",
    ]
    for question in questions:
        print(question, "→", rewrite_retrieval_query(question))
