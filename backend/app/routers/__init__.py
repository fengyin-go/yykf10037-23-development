"""业务路由汇总：伤员转运专用路由 + 通用资源路由 + 跨模块协同路由。

专用路由先注册，避免 /api/medical-transfer/pending 被通用 /api/{module}/{entry_id} 抢先匹配。
"""
from __future__ import annotations

from app.routers import cross_module, medical_transfer, resource

ROUTERS = [medical_transfer, resource, cross_module]
