"""桌面预览图一次运行内使用的状态。"""

from typing import Any, TypedDict


class PreviewState(TypedDict):
    messages: list[dict]
    pending_calls: list[Any]
    tool_results: list[dict]
    tool_batches: int
    batch_has_error: bool
    answer: str | None
