"""业务路由汇总：通用资源路由按模块 key 分派，联合归档使用独立领域路由。"""
from __future__ import annotations

from app.routers import archive, resource

# 联合归档的 /api/archive/... 多段路径先注册，避免与通用 /api/{module} 动态路由混淆。
ROUTERS = [archive, resource]
