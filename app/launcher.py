"""Windows 桌面启动入口。服务与控制窗口在同一个进程中运行。"""

from http.client import HTTPConnection, HTTPException
import os
import socket
import sys
from threading import Thread
import time
from urllib.parse import urlsplit
import urllib.request
import webbrowser


HOST = "127.0.0.1"
PORT = 8014


def existing_assistant(port):
    # 同时双击时，另一个进程可能刚绑定端口，还没开始接收 HTTP 请求。
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        connection = HTTPConnection(HOST, port, timeout=0.5)
        try:
            connection.request("GET", "/")
            response = connection.getresponse()
            return response.status == 200 and response.getheader("X-Desktop-Agent") == "desktop-agent"
        except (OSError, HTTPException):
            time.sleep(0.1)
        finally:
            connection.close()
    return False


def prefer_direct_model(base_url):
    """Only alter the launcher's process environment, before creating model clients."""
    host = urlsplit(base_url).hostname
    if not host:
        raise ValueError("缺少模型服务主机名")
    # Windows 可能只在注册表中配置了代理。单独设置 NO_PROXY 前保留它们。
    proxies = urllib.request.getproxies()
    for scheme in ("http", "https", "all"):
        if proxies.get(scheme):
            os.environ.setdefault(scheme.upper() + "_PROXY", proxies[scheme])
    exclusions = proxies.get("no", "").split(",")
    if host not in exclusions and "*" not in exclusions:
        exclusions.append(host)
    os.environ["NO_PROXY"] = ",".join(filter(None, exclusions))


def main():
    import tkinter as tk
    from tkinter import messagebox, ttk

    direct = "--direct" in sys.argv[1:]
    root = tk.Tk()
    root.withdraw()
    root.title("桌面资料助手 · 模型直连" if direct else "桌面资料助手")
    url = f"http://{HOST}:{PORT}/"

    def open_page():
        try:
            if webbrowser.open(url):
                return
        except OSError:
            pass
        messagebox.showinfo("打开提问页面", f"请在浏览器中打开 {url}", parent=root)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, PORT))
        except OSError as error:
            if existing_assistant(PORT):
                if direct:
                    messagebox.showinfo("助手正在运行", "请在原启动器点“退出助手”，再双击直连启动。", parent=root)
                else:
                    open_page()
            else:
                messagebox.showerror("启动失败", f"无法使用本地端口 {PORT}。\n{error}", parent=root)
            root.destroy()
            return

        try:
            if direct:
                from app.core.config import load_client_config
                prefer_direct_model(load_client_config()["base_url"])
            import uvicorn
            from app.api.main import app
        except ValueError as error:
            messagebox.showerror("直连配置错误", str(error), parent=root)
            root.destroy()
            return
        except ImportError as error:
            messagebox.showerror("缺少运行依赖", f"{error}\n请按 README 安装项目依赖后再打开。", parent=root)
            root.destroy()
            return

        config = uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=5)
        server = uvicorn.Server(config)
        worker = Thread(target=server.run, kwargs={"sockets": [listener]})
        frame = ttk.Frame(root, padding=20)
        frame.pack()
        status = ttk.Label(frame, text="正在启动本地服务…")
        status.pack(anchor="w", pady=(0, 10))
        open_button = ttk.Button(frame, text="打开提问页面", command=open_page, state="disabled")
        open_button.pack(side="left", padx=(0, 8))
        ttk.Button(frame, text="退出助手", command=root.destroy).pack(side="left")

        def wait_until_ready():
            if not worker.is_alive():
                messagebox.showerror("启动失败", "本地服务未能启动。请检查运行环境。", parent=root)
                root.destroy()
            elif server.started:
                status.configure(text=f"服务已启动  {url}")
                open_button.configure(state="normal")
                open_page()
            else:
                root.after(100, wait_until_ready)

        worker.start()
        try:
            root.deiconify()
            root.after(100, wait_until_ready)
            root.mainloop()
        finally:
            server.should_exit = True
            worker.join()


if __name__ == "__main__":
    main()
