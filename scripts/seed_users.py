# -*- coding: utf-8 -*-
"""灌演示用户（幂等）。用法：.venv/bin/python scripts/seed_users.py"""
import sys
sys.path.insert(0, ".")
from src.app import auth

seeded = auth.seed_demo_users()
if seeded:
    print("已创建演示用户：")
    for name, pw in seeded:
        print("  %s / %s" % (name, pw))
else:
    print("演示用户已存在，无变化。")
