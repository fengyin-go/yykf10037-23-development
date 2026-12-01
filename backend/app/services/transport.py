"""交通调度领域服务：货车按通用动作流转，救护车发车必须核验乘车签放联。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _is_transfer_vehicle(vehicle: dict[str, Any]) -> bool:
    return (
        str(vehicle.get("车辆用途", "")).strip() == "伤员转运"
        or "救护车" in str(vehicle.get("车辆类型", ""))
    )


class TransportService(BaseModuleService):
    MODULE = "transport"
    ENTITY = "交通单"
    OPERATION_TERM = "确认发车"
    LIST_FIELDS = [
        "车辆编号", "车辆类型", "车辆用途", "座位数", "出发地点", "目的地",
        "运输任务", "驾驶员", "调度状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["车辆编号", "车辆类型", "出发地点"]
    STATUS_ORDER = ["草稿", "待确认", "运输中", "已完成"]
    ACTION_RULES = {"确认发车": "运输中", "改派任务": "待确认", "完成运输": "已完成"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "确认发车" and _is_transfer_vehicle(entry):
            return None, (
                f"车辆 {entry.get('车辆编号')} 为伤员转运车辆，确认发车必须逐条核验乘车签放联，"
                "回传实际接走的伤员和陪护"
            )
        return super().run_action(entry_id, action)
