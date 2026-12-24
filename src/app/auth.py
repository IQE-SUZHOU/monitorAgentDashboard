# -*- coding: utf-8 -*-
"""鉴权与用户/组/权限管理（自预览版 backend/auth.py 迁移，适配 PG/SQLAlchemy）。

机制不变（预览版已验证）：
- 密码：pbkdf2-hmac-sha256 + 随机盐，存 pbkdf2_sha256$iter$salt$hash，不存明文；
- 会话：服务端 sessions 表，cookie 只放 token（HttpOnly），退出即吊销，活跃滑动续期；
- 权限：user_groups.perms（JSON 数组），写侧接口服务端按组权限校验；
- 权限项：review = 提交人工审查；manage_users = 用户/组/权限管理（管理员）。
- 默认账号：空库首次启动只创建一个管理员 adm / admin123；其余账号由管理员在界面添加。
"""
import hashlib
import hmac
import json
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import MetaData, Table, create_engine, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from ..access.config import DATABASE_URL

PERMS = ["review", "manage_users"]
COOKIE = "ma_sid"
ITER = 120000
SESSION_DAYS = 7
USERNAME_RE = re.compile(r"^[A-Za-z0-9]+$")

DEFAULT_ADMIN_USER = "adm"
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_GROUP = "管理员"
DEFAULT_GROUPS = (
    ("管理员", ["review", "manage_users"]),
    ("工程师", ["review"]),
    ("访客", []),
)

_engine = None
_meta = MetaData()
_tables = {}
_lock = threading.Lock()


def _t(name):
    global _engine
    tbl = _tables.get(name)
    if tbl is not None:
        return tbl
    with _lock:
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


def ensure_default_admin():
    """空库首次启动创建唯一默认管理员 adm / admin123；已有用户则不做任何改动。

    用户组补齐是幂等的（ON CONFLICT DO NOTHING，不覆盖管理员改过的权限）；
    用户写入也带 ON CONFLICT，多 worker 同时启动不会重复建号。
    返回 True 表示本次确实创建了默认管理员。
    """
    users, groups = _t("users"), _t("user_groups")
    with _engine.begin() as conn:
        conn.execute(
            pg_insert(groups)
            .values([{"name": n, "perms": json.dumps(p)} for n, p in DEFAULT_GROUPS])
            .on_conflict_do_nothing(index_elements=["name"]))
        if conn.execute(select(users.c.id).limit(1)).first() is not None:
            return False
        gid = conn.execute(select(groups.c.id)
                           .where(groups.c.name == DEFAULT_ADMIN_GROUP)).scalar_one()
        created = conn.execute(
            pg_insert(users)
            .values(username=DEFAULT_ADMIN_USER,
                    pw_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
                    group_id=gid, created_at=datetime.now(timezone.utc))
            .on_conflict_do_nothing(index_elements=["username"])
            .returning(users.c.id)).first()
    return created is not None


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
    try:
        with _engine.begin() as conn:
            conn.execute(insert(sessions).values(
                token_hash=_th(token), user_id=row.id, created_at=now,
                expires_at=now + timedelta(days=SESSION_DAYS)))
    except IntegrityError:
        # 校验通过后被管理员删除账号：会话外键失败，按登录失败处理
        return None
    return {"id": row.id, "name": row.username, "group": row.gname,
            "perms": json.loads(row.perms), "token": token}


def user_by_token(token):
    """未登录/过期返回 None；有效则滑动续期（剩余不足 6 天时写库续到 7 天）。"""
    if not token:
        return None
    users, groups, sessions = _t("users"), _t("user_groups"), _t("sessions")
    th = _th(token)
    now = datetime.now(timezone.utc)
    with _engine.connect() as conn:
        row = conn.execute(
            select(sessions.c.expires_at, users.c.id, users.c.username,
                   groups.c.name.label("gname"), groups.c.perms)
            .join(users, sessions.c.user_id == users.c.id)
            .join(groups, users.c.group_id == groups.c.id)
            .where(sessions.c.token_hash == th)).first()
    if not row:
        return None
    if row.expires_at <= now:
        with _engine.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.token_hash == th))
        return None
    if row.expires_at - now < timedelta(days=SESSION_DAYS - 1):
        with _engine.begin() as conn:
            conn.execute(update(sessions).where(sessions.c.token_hash == th)
                         .values(expires_at=now + timedelta(days=SESSION_DAYS)))
    return {"id": row.id, "name": row.username, "group": row.gname,
            "perms": json.loads(row.perms)}


def logout(token):
    if not token:
        return
    sessions = _t("sessions")
    with _engine.begin() as conn:
        conn.execute(delete(sessions).where(sessions.c.token_hash == _th(token)))


def change_password(uid, old_password, new_password, current_token):
    """本人修改密码：校验原密码，更新哈希，并吊销该账号的其他会话（保留当前）。"""
    users, sessions = _t("users"), _t("sessions")
    if len(new_password or "") < 6:
        raise ValueError("新密码至少 6 位")
    if not old_password:
        raise ValueError("请输入原密码")
    with _engine.begin() as conn:
        row = conn.execute(select(users.c.pw_hash).where(users.c.id == uid)
                           .with_for_update()).first()
        if row is None:
            raise ValueError("用户不存在")
        if not verify_password(old_password, row.pw_hash):
            raise ValueError("原密码不正确")
        conn.execute(update(users).where(users.c.id == uid)
                     .values(pw_hash=hash_password(new_password)))
        conn.execute(delete(sessions).where(
            sessions.c.user_id == uid,
            sessions.c.token_hash != _th(current_token or "")))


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


def set_group_perms(gid, perms, acting_id=None):
    groups, users = _t("user_groups"), _t("users")
    perms = [p for p in PERMS if p in (perms or [])]
    with _engine.begin() as conn:
        row = conn.execute(select(groups.c.perms).where(groups.c.id == gid)
                           .with_for_update()).first()
        if row is None:
            raise ValueError("用户组不存在")
        if (acting_id is not None and "manage_users" in json.loads(row.perms)
                and "manage_users" not in perms):
            mine = conn.execute(select(users.c.group_id)
                                .where(users.c.id == acting_id)).first()
            if mine is not None and mine.group_id == gid:
                raise ValueError("不能移除当前登录账号所在用户组的 manage_users 权限")
        conn.execute(update(groups).where(groups.c.id == gid)
                     .values(perms=json.dumps(perms)))


def create_user(username, password, group_id):
    users, groups = _t("users"), _t("user_groups")
    if not username or not USERNAME_RE.fullmatch(username):
        raise ValueError("用户名只允许英文和数字")
    if len(password or "") < 6:
        raise ValueError("密码至少 6 位")
    with _engine.begin() as conn:
        if conn.execute(select(groups.c.id).where(groups.c.id == group_id)).first() is None:
            raise ValueError("用户组不存在")
        row = conn.execute(
            pg_insert(users)
            .values(username=username, pw_hash=hash_password(password),
                    group_id=group_id, created_at=datetime.now(timezone.utc))
            .on_conflict_do_nothing(index_elements=["username"])
            .returning(users.c.id)).first()
        if row is None:
            raise ValueError("用户名已存在")
    return {"username": username, "group_id": group_id}


def update_user(uid, group_id=None, password=None, acting_id=None, keep_token=None):
    """管理员更新用户组/重置密码。重置密码会吊销该用户会话（本人改自己时保留当前会话）。"""
    users, groups, sessions = _t("users"), _t("user_groups"), _t("sessions")
    with _engine.begin() as conn:
        if conn.execute(select(users.c.id).where(users.c.id == uid)
                        .with_for_update()).first() is None:
            raise ValueError("用户不存在")
        if group_id is not None:
            g = conn.execute(select(groups.c.perms).where(groups.c.id == group_id)).first()
            if g is None:
                raise ValueError("用户组不存在")
            if (acting_id is not None and uid == acting_id
                    and "manage_users" not in json.loads(g.perms)):
                raise ValueError("不能把当前登录账号改到没有 manage_users 权限的用户组")
            conn.execute(update(users).where(users.c.id == uid).values(group_id=group_id))
        if password is not None:
            if len(password) < 6:
                raise ValueError("密码至少 6 位")
            conn.execute(update(users).where(users.c.id == uid)
                         .values(pw_hash=hash_password(password)))
            if keep_token:
                conn.execute(delete(sessions).where(
                    sessions.c.user_id == uid,
                    sessions.c.token_hash != _th(keep_token)))
            else:
                conn.execute(delete(sessions).where(sessions.c.user_id == uid))


def delete_user(uid, acting_id):
    users, sessions = _t("users"), _t("sessions")
    if uid == acting_id:
        raise ValueError("不能删除当前登录账号")
    with _engine.begin() as conn:
        if conn.execute(select(users.c.id).where(users.c.id == uid)
                        .with_for_update()).first() is None:
            raise ValueError("用户不存在")
        conn.execute(delete(sessions).where(sessions.c.user_id == uid))
        conn.execute(delete(users).where(users.c.id == uid))
