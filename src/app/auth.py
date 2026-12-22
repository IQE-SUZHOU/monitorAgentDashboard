# -*- coding: utf-8 -*-
"""鉴权与用户/组/权限管理（自预览版 backend/auth.py 迁移，适配 PG/SQLAlchemy）。

机制不变（预览版已验证）：
- 密码：pbkdf2-hmac-sha256 + 随机盐，存 pbkdf2_sha256$iter$salt$hash，不存明文；
- 会话：服务端 sessions 表，cookie 只放 token（HttpOnly），退出即吊销，活跃滑动续期；
- 权限：user_groups.perms（JSON 数组），写侧接口服务端按组权限校验；
- 权限项：review = 提交人工审查；manage_users = 用户/组/权限管理（管理员）。
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import MetaData, Table, create_engine, delete, insert, select, update

from ..access.config import DATABASE_URL

PERMS = ["review", "manage_users"]
COOKIE = "ma_sid"
ITER = 120000
SESSION_DAYS = 7

_engine = None
_meta = MetaData()
_tables = {}


def _t(name):
    global _engine
    if _engine is None:
        _engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    if name not in _tables:
        with _engine.connect() as conn:
            _tables[name] = Table(name, _meta, autoload_with=conn)
    return _tables[name]


def hash_password(pw):
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITER)
    return "pbkdf2_sha256$%d$%s$%s" % (ITER, salt, h.hex())


def verify_password(pw, stored):
    try:
        algo, iter_s, salt, want = stored.split("$")
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(iter_s))
        return hmac.compare_digest(h.hex(), want)
    except Exception:  # noqa: BLE001 —— 哈希格式异常一律按校验失败处理
        return False


def _th(token):
    return hashlib.sha256(token.encode()).hexdigest()


def seed_demo_users():
    """首次初始化灌三个演示用户（幂等）；返回 [(用户名, 密码)] 供启动提示。"""
    users, groups = _t("users"), _t("user_groups")
    seeded = []
    with _engine.begin() as conn:
        if conn.execute(select(groups.c.id).limit(1)).first() is None:
            conn.execute(insert(groups), [
                {"name": "管理员", "perms": json.dumps(["review", "manage_users"])},
                {"name": "工程师", "perms": json.dumps(["review"])},
                {"name": "访客", "perms": json.dumps([])},
            ])
        gmap = {r.name: r.id for r in conn.execute(select(groups)).all()}
        for username, pw, g in [("amd", "admin123", "管理员"),
                                ("张三", "test123", "工程师"),
                                ("李四", "test123", "工程师")]:
            exists = conn.execute(select(users.c.id).where(users.c.username == username)).first()
            if exists is None:
                conn.execute(insert(users).values(
                    username=username, pw_hash=hash_password(pw),
                    group_id=gmap[g], created_at=datetime.now(timezone.utc)))
                seeded.append((username, pw))
    return seeded


def login(username, password):
    users, groups, sessions = _t("users"), _t("user_groups"), _t("sessions")
    with _engine.connect() as conn:
        row = conn.execute(
            select(users.c.id, users.c.username, users.c.pw_hash,
                   groups.c.name.label("gname"), groups.c.perms)
            .join(groups, users.c.group_id == groups.c.id)
            .where(users.c.username == username)).first()
    if not row or not verify_password(password, row.pw_hash):
        return None
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with _engine.begin() as conn:
        conn.execute(insert(sessions).values(
            token_hash=_th(token), user_id=row.id, created_at=now,
            expires_at=now + timedelta(days=SESSION_DAYS)))
    return {"id": row.id, "name": row.username, "group": row.gname,
            "perms": json.loads(row.perms), "token": token}


def user_by_token(token):
    """未登录/过期返回 None；有效则滑动续期。"""
    if not token:
        return None
    users, groups, sessions = _t("users"), _t("user_groups"), _t("sessions")
    now = datetime.now(timezone.utc)
    with _engine.begin() as conn:
        row = conn.execute(
            select(sessions.c.expires_at, users.c.id, users.c.username,
                   groups.c.name.label("gname"), groups.c.perms)
            .join(users, sessions.c.user_id == users.c.id)
            .join(groups, users.c.group_id == groups.c.id)
            .where(sessions.c.token_hash == _th(token))).first()
        if not row:
            return None
        if row.expires_at < now:
            conn.execute(delete(sessions).where(sessions.c.token_hash == _th(token)))
            return None
        conn.execute(update(sessions)
                     .where(sessions.c.token_hash == _th(token))
                     .values(expires_at=now + timedelta(days=SESSION_DAYS)))
    return {"id": row.id, "name": row.username, "group": row.gname,
            "perms": json.loads(row.perms)}


def logout(token):
    if not token:
        return
    sessions = _t("sessions")
    with _engine.begin() as conn:
        conn.execute(delete(sessions).where(sessions.c.token_hash == _th(token)))


# ---- 用户管理（manage_users） ----

def list_users():
    users, groups = _t("users"), _t("user_groups")
    with _engine.connect() as conn:
        return [{"id": r.id, "username": r.username, "group": r.gname,
                 "group_id": r.gid, "created_at": r.created_at}
                for r in conn.execute(
                    select(users.c.id, users.c.username, users.c.created_at,
                           groups.c.id.label("gid"), groups.c.name.label("gname"))
                    .join(groups, users.c.group_id == groups.c.id)
                    .order_by(users.c.id)).all()]


def list_groups():
    groups = _t("user_groups")
    with _engine.connect() as conn:
        return [{"id": r.id, "name": r.name, "perms": json.loads(r.perms)}
                for r in conn.execute(select(groups).order_by(groups.c.id)).all()]


def set_group_perms(gid, perms):
    groups = _t("user_groups")
    perms = [p for p in PERMS if p in (perms or [])]
    with _engine.begin() as conn:
        conn.execute(update(groups).where(groups.c.id == gid)
                     .values(perms=json.dumps(perms)))


def create_user(username, password, group_id):
    users, groups = _t("users"), _t("user_groups")
    if not username or len(password or "") < 6:
        raise ValueError("用户名必填，密码至少 6 位")
    with _engine.begin() as conn:
        if conn.execute(select(users.c.id).where(users.c.username == username)).first():
            raise ValueError("用户名已存在")
        if conn.execute(select(groups.c.id).where(groups.c.id == group_id)).first() is None:
            raise ValueError("用户组不存在")
        conn.execute(insert(users).values(
            username=username, pw_hash=hash_password(password),
            group_id=group_id, created_at=datetime.now(timezone.utc)))
    return {"username": username, "group_id": group_id}


def update_user(uid, group_id=None, password=None):
    users, groups = _t("users"), _t("user_groups")
    with _engine.begin() as conn:
        if conn.execute(select(users.c.id).where(users.c.id == uid)).first() is None:
            raise ValueError("用户不存在")
        if group_id is not None:
            if conn.execute(select(groups.c.id).where(groups.c.id == group_id)).first() is None:
                raise ValueError("用户组不存在")
            conn.execute(update(users).where(users.c.id == uid).values(group_id=group_id))
        if password is not None:
            if len(password) < 6:
                raise ValueError("密码至少 6 位")
            conn.execute(update(users).where(users.c.id == uid)
                         .values(pw_hash=hash_password(password)))


def delete_user(uid, acting_id):
    users, sessions = _t("users"), _t("sessions")
    if uid == acting_id:
        raise ValueError("不能删除当前登录账号")
    with _engine.begin() as conn:
        if conn.execute(select(users.c.id).where(users.c.id == uid)).first() is None:
            raise ValueError("用户不存在")
        conn.execute(delete(sessions).where(sessions.c.user_id == uid))
        conn.execute(delete(users).where(users.c.id == uid))
