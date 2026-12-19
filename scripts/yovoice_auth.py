"""Shared local YoVoice credential and process launcher. Never print the token."""
import argparse
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import tempfile

from common import ProjectError

TOKEN_ENV = "YOVOICE_API_TOKEN"


def token_file():
    return Path(__file__).resolve().parents[1] / "yovoice.token"


def shared_token(*, create=False):
    path = token_file()
    try:
        if path.parent.is_symlink():
            raise ProjectError("共享令牌目录不能是符号链接")
        if create and not path.exists():
            # Publish a complete file without replacing a simultaneous starter's token.
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".yovoice.token.", mode="w") as tmp:
                os.fchmod(tmp.fileno(), 0o600)
                tmp.write(secrets.token_hex(32) + "\n")
                tmp.flush()
                try:
                    os.link(tmp.name, path)
                except FileExistsError:
                    pass
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise ProjectError("共享令牌必须是当前用户的普通文件")
            if stat.S_IMODE(info.st_mode) != 0o600:
                raise ProjectError(f"请修正共享令牌权限：chmod 600 {path}")
            raw = stream.read(128)
        if not re.fullmatch(rb"[0-9a-fA-F]{64}\n?", raw):
            raise ProjectError(f"共享令牌格式异常，请检查 {path}，原文件未覆盖")
        return raw.strip().decode("ascii")
    except FileNotFoundError as exc:
        if not create:
            return ""
        raise ProjectError(f"不能创建共享令牌：{path}") from exc
    except OSError as exc:
        raise ProjectError(f"无法安全读写共享令牌：{path}，请检查文件和目录权限") from exc


def client_token(base_url, token_env):
    # External services and custom environment variables never use our local file.
    if token_env == TOKEN_ENV and re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[0-9]+", base_url):
        token = shared_token()
        if token:
            return token
    return os.environ.get(token_env, "")


def main():
    parser = argparse.ArgumentParser(description="使用本机共享令牌启动工作台或 YoVoice")
    parser.add_argument("service", choices=["web", "serve"])
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.service == "web":
        command = [sys.executable, "-m", "web.backend.main"]
    else:
        cli = shutil.which("yovoice")
        if not cli:
            parser.error("未找到 yovoice，请确认 YoVoice CLI 已加入 PATH")
        if not 1 <= args.port <= 65535:
            parser.error("端口必须在 1 到 65535 之间")
        address = f"127.0.0.1:{args.port}"
        command = [cli, "serve", "--data-dir", str(Path.home() / ".yovoice"),
                   "--listen", address, "--generation-timeout", "30m"]
        print(f"启动 YoVoice serve · http://{address} · Ctrl+C 停止", flush=True)
    try:
        token = shared_token(create=True)
        if args.service == "serve":
            os.environ[TOKEN_ENV] = token
        else:
            # Web and TTS clients read the file directly. Do not leak the token
            # into unrelated rendering tools or npm subprocesses.
            os.environ.pop(TOKEN_ENV, None)
    except ProjectError as exc:
        parser.error(str(exc))
    os.execv(command[0], command)


if __name__ == "__main__":
    main()
