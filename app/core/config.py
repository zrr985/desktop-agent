import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

MODEL_NAME = "qwen-plus"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_client_config():
    try:
        with ENV_FILE.open(encoding="utf-8-sig") as file:
            values = dotenv_values(stream=file, interpolate=False)
    except FileNotFoundError:
        values = {}
    except (OSError, UnicodeError):
        raise ValueError("无法读取项目 .env，请检查文件权限和 UTF-8 编码") from None

    api_key = (os.getenv("DASHSCOPE_API_KEY", values.get("DASHSCOPE_API_KEY")) or "").strip()
    base_url = (os.getenv("DASHSCOPE_BASE_URL", values.get("DASHSCOPE_BASE_URL")) or "").strip()

    if not api_key:
        raise ValueError("缺少 DASHSCOPE_API_KEY")
    if not base_url:
        raise ValueError("缺少 DASHSCOPE_BASE_URL")

    try:
        url = urlsplit(base_url)
        valid_url = (
            url.scheme in ("http", "https") and bool(url.hostname)
            and not url.username and not url.password and not url.query
            and not url.fragment and not any(char.isspace() for char in base_url)
        )
        url.port  # 同时拒绝非法端口。
    except ValueError:
        valid_url = False
    if not valid_url:
        raise ValueError("DASHSCOPE_BASE_URL 格式错误，请填写完整的 HTTP(S) 兼容接口地址")

    return {
        "api_key": api_key,
        "base_url": base_url,
        "timeout": 20.0,
        "max_retries": 0,
    }
