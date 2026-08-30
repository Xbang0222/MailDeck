#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
启动脚本 - 智能初始化环境变量并启动 Flask 应用
"""

import os
import secrets
import shutil
import sys

from dotenv import load_dotenv


def ensure_env_file():
    """确保 .env 存在，并为首次本地启动生成安全凭据。"""
    env_file = ".env"
    env_example = ".env.example"

    # 1. 如果 .env 不存在，从 .env.example 复制
    if not os.path.exists(env_file):
        if os.path.exists(env_example):
            print(f"⚠️  未找到 {env_file}，从 {env_example} 复制...")
            shutil.copy(env_example, env_file)
        else:
            print(f"❌ 错误：{env_example} 文件不存在")
            sys.exit(1)

    # 2. 读取 .env 文件内容
    with open(env_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    def replace_or_insert(key, value):
        prefix = f"{key}="
        for index, line in enumerate(lines):
            if line.strip().startswith(prefix):
                lines[index] = f"{prefix}{value}\n"
                return
        lines.insert(0, f"{prefix}{value}\n")

    values = {}
    for line in lines:
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()

    generated = []
    if values.get("SECRET_KEY") in {None, "", "your-secret-key-here"}:
        replace_or_insert("SECRET_KEY", secrets.token_hex(32))
        generated.append("SECRET_KEY")
    if values.get("LOGIN_PASSWORD") in {
        None,
        "",
        "admin123",
        "replace-with-a-strong-password",
    }:
        replace_or_insert("LOGIN_PASSWORD", secrets.token_urlsafe(18))
        generated.append("LOGIN_PASSWORD")

    if generated:
        with open(env_file, "w", encoding="utf-8") as f:
            f.writelines(lines)
        try:
            os.chmod(env_file, 0o600)
        except OSError:
            pass
        print(f"✅ 已生成 {', '.join(generated)} 并安全写入 {env_file}")
        print("⚠️  请直接打开 .env 查看登录密码，并备份该文件；启动日志不会输出密钥。")
    else:
        print("✅ 使用现有的安全凭据")


def main():
    """初始化本地环境并以前台模式运行应用。"""
    ensure_env_file()
    load_dotenv()

    if not os.getenv("SECRET_KEY") or not os.getenv("LOGIN_PASSWORD"):
        print("❌ 错误：SECRET_KEY 或 LOGIN_PASSWORD 环境变量未设置")
        raise SystemExit(1)

    # 使用 exec 运行 web_outlook_app.py，保持 __name__ == "__main__"
    with open("web_outlook_app.py", "r", encoding="utf-8") as f:
        code = f.read()
    exec(code, {"__name__": "__main__", "__file__": "web_outlook_app.py"})


if __name__ == "__main__":
    main()
