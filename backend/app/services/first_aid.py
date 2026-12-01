"""医疗救治领域服务：逐条救治记录之外，转送必须走伤员转运的乘车签放流程。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class FirstAidService(BaseModuleService):
    MODULE = "first_aid"
    ENTITY = "救治记录"
    OPERATION_TERM = "确认转送"
    LIST_FIELDS = [
        "伤者姓名", "伤情类别", "伤情等级", "需要陪护", "陪护人数",
        "身份核对", "救治措施", "救治人员", "救治时间", "转运去向",
        "签放状态", "救治状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["伤者姓名", "伤情类别", "救治措施"]
    STATUS_ORDER = ["草稿", "待确认", "已转送", "已出院"]
    ACTION_RULES = {"确认转送": "已转送", "就地处置": "待确认", "出院登记": "已出院"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "确认转送":
            return None, (
                "确认转送必须通过「伤员转运」批量签发乘车签放联，"
                "并由司机回传实际接走后核对推进；未签放、未上车的人员不能当作已转送"
            )
        return super().run_action(entry_id, action)
