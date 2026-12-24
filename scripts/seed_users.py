# -*- coding: utf-8 -*-
"""初始化默认管理员（仅 users 表为空时创建 amd / admin123；幂等）。

用法：.venv/bin/python scripts/seed_users.py
"""
import sys
sys.path.insert(0, ".")
from src.app import auth

created = auth.ensure_default_admin()
if created:
    print("已创建默认管理员：%s / %s（请登录后尽快修改密码）"
          % (auth.DEFAULT_ADMIN_USER, auth.DEFAULT_ADMIN_PASSWORD))
else:
    print("users 表已有账号（或默认管理员已存在），未做改动。")
