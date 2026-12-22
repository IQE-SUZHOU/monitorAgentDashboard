# -*- coding: utf-8 -*-
"""访问层接缝（D12）：业务代码只依赖 interface.StorageBackend 的方法签名。

包名用 access 而非 storage：上游统一包的实现位置是 src/storage，避免同名冲突。
实现选择由 STORAGE_BACKEND 环境变量控制（api | direct）。
"""
from .config import STORAGE_BACKEND, DATABASE_URL
from .interface import StorageBackend, StorageError


def get_backend() -> StorageBackend:
    """按配置返回访问层实现；启动期调用一次，全局复用。"""
    if STORAGE_BACKEND == "api":
        from .api_impl import ApiBackend
        return ApiBackend(DATABASE_URL)
    if STORAGE_BACKEND == "direct":
        from .direct_impl import DirectBackend
        return DirectBackend(DATABASE_URL)
    raise StorageError("STORAGE_BACKEND 须为 api 或 direct，当前为：%r" % STORAGE_BACKEND)
