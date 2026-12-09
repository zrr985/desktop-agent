import os

MODEL_NAME = "qwen-plus"


def load_client_config():
    api_key = os.getenv("DASHSCOPE_API_KEY")
    base_url = os.getenv("DASHSCOPE_BASE_URL")

    if not api_key:
        raise ValueError("缺少 DASHSCOPE_API_KEY")
    if not base_url:
        raise ValueError("缺少 DASHSCOPE_BASE_URL")

    return {
        "api_key": api_key,
        "base_url": base_url,
        "timeout": 20.0,
        "max_retries": 0,
    }