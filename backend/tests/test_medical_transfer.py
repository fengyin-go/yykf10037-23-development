"""测试伤员批量转运：乘车签放、席位（含陪护）、候补接续、司机核验、回执核对与幂等。"""
from __future__ import annotations

import unittest

from app.seed import SEED_ROWS
from app.services.first_aid import FirstAidService
from app.services.medical_transfer import MedicalTransferService
from app.services.transport import TransportService
from app.store import store

AMB_THREE = 5   # 三座救护车：座位数 3，含陪护
AMB_FOUR = 6    # 四座救护车
CHEN, LI, ZHOU = 5, 6, 7  # 陈国华(1席)、李秀兰(1席)、周小峰(危重, 1伤员+1陪护=2席)


class MedicalTransferTestBase(unittest.TestCase):
    def setUp(self) -> None:
        store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
        self.service = MedicalTransferService()

    def pending(self) -> dict[int, dict]:
        return {int(item["id"]): item for item in self.service.pending_casualties()}

    def slip(self, slip_id: int) -> dict:
        return store.find("medical_transfer", slip_id)

    def arrange(self, vehicle: int, casualty_ids: list[int], key: str = "") -> tuple[dict | None, str, bool]:
        return self.service.batch_arrange({
            "vehicle_id": vehicle,
            "casualty_ids": casualty_ids,
            "idempotency_key": key,
        })


class TestBatchArrangement(MedicalTransferTestBase):
    """批量安排：三座救护车先接两位常规伤员，危重伤员带陪护进入候补。"""

    def test_two_regular_casualties_take_two_of_three_seats(self):
        slip, message, applied = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        self.assertTrue(applied)
        self.assertIsNotNone(slip)
        self.assertEqual(slip["status"], "已签放")
        self.assertEqual(slip["已签放座位"], 2)
        self.assertEqual(slip["车辆座位数"], 3)
        self.assertIn("2/3 席", message)
        # 未签放时不改变救治状态，更不会被当作已转送
        self.assertEqual(store.find("first_aid", CHEN)["status"], "待确认")
        self.assertEqual(store.find("first_aid", LI)["status"], "待确认")
        # 已被签放的伤员不能再被另一辆车接走
        self.assertFalse(self.pending()[CHEN]["可安排"])
        self.assertIn("已签放", self.pending()[CHEN]["锁定原因"])

    def test_critical_with_companion_contends_for_same_vehicle_and_waits(self):
        first, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        self.assertIsNotNone(first)
        second, message, applied = self.arrange(AMB_THREE, [ZHOU], key="critical-contend")
        self.assertTrue(applied)
        self.assertIsNotNone(second)
        # 剩余 1 席，危重带 1 名陪护需 2 席，不能签放，进入候补
        self.assertEqual(second["status"], "候补待安排")
        self.assertEqual(second["已签放座位"], 0)
        self.assertEqual(second["候补人数"], 1)
        candidate = second["候补"][0]
        self.assertEqual(candidate["救治记录id"], ZHOU)
        self.assertIn("接续照护", candidate)
        self.assertIn("继续", candidate["接续照护"])
        self.assertIn("候补", message)
        self.assertEqual(store.find("first_aid", ZHOU)["status"], "待确认")
        # 候补信息回显在待转送列表
        pending = self.pending()[ZHOU]
        self.assertIsNotNone(pending["候补"])
        self.assertEqual(pending["候补"]["车辆编号"], "AMB-闽A-03001")

    def test_three_selected_casualties_exceed_three_seats(self):
        slip, message, applied = self.arrange(AMB_THREE, [CHEN, LI, ZHOU], key="three-select")
        self.assertTrue(applied)
        self.assertEqual(slip["已签放座位"], 2)
        self.assertEqual(slip["车辆座位数"], 3)
        self.assertEqual(len(slip["伤员"]), 2)
        self.assertEqual(len(slip["候补"]), 1)
        self.assertEqual(slip["候补"][0]["救治记录id"], ZHOU)
        self.assertIn("席位不足", message)

    def test_waitlisted_can_be_rearranged_on_another_vehicle(self):
        self.arrange(AMB_THREE, [CHEN, LI, ZHOU], key="three-select")
        slip, message, applied = self.arrange(AMB_FOUR, [ZHOU], key="critical-four")
        self.assertTrue(applied)
        self.assertEqual(slip["status"], "已签放")
        self.assertEqual(slip["已签放座位"], 2)
        self.assertIn("2/4 席", message)
        # 原候补记录标记为已另行安排；原签放联仍保留已签放的常规伤员，继续待发车
        original = self.service.list_slips()[1]
        self.assertEqual(original["候补"][0]["候补状态"], "已另行安排")
        self.assertEqual(original["status"], "已签放")

    def test_waitlist_only_slip_closes_after_rearrangement(self):
        self.arrange(AMB_THREE, [CHEN, LI], key="regular")
        wait_slip, _, _ = self.arrange(AMB_THREE, [ZHOU], key="critical")
        self.assertEqual(wait_slip["status"], "候补待安排")
        moved, _, _ = self.arrange(AMB_FOUR, [ZHOU], key="moved")
        self.assertEqual(moved["status"], "已签放")
        self.assertEqual(self.slip(wait_slip["id"])["status"], "已完成")
        self.assertFalse(self.slip(wait_slip["id"])["pending"])

    def test_duplicate_submission_only_applies_once(self):
        slip, _, applied = self.arrange(AMB_THREE, [CHEN], key="same-key")
        self.assertTrue(applied)
        slip2, message, applied2 = self.arrange(AMB_THREE, [CHEN], key="same-key")
        self.assertFalse(applied2)
        self.assertEqual(slip2["id"], slip["id"])
        self.assertIn("重复提交已忽略", message)
        self.assertEqual(len(self.service.list_slips()), 1)
        # 同一伤员已签放，换车辆再提交也被拒绝，不会重复接走
        other, error, applied3 = self.arrange(AMB_FOUR, [CHEN], key="another-key")
        self.assertFalse(applied3)
        self.assertIsNone(other)
        self.assertIn("已签放", error)

    def test_non_transfer_vehicle_rejected(self):
        slip, message, applied = self.arrange(1, [CHEN], key="cargo")
        self.assertFalse(applied)
        self.assertIsNone(slip)
        self.assertIn("不是伤员转运车辆", message)

    def test_companion_name_required_for_critical(self):
        casualty = store.find("first_aid", ZHOU)
        casualty["陪护姓名"] = ""
        slip, message, applied = self.arrange(AMB_FOUR, [ZHOU], key="no-companion")
        self.assertFalse(applied)
        self.assertIsNone(slip)
        self.assertIn("陪护姓名", message)

    def test_missing_seats_rejected(self):
        vehicle = store.find("transport", AMB_FOUR)
        vehicle["座位数"] = 0
        slip, message, applied = self.arrange(AMB_FOUR, [CHEN], key="no-seats")
        self.assertFalse(applied)
        self.assertIn("座位", message)


class TestDriverDeparture(MedicalTransferTestBase):
    """司机确认发车：逐条核签放联与身份，只接走实际确认的成员。"""

    def test_depart_takes_signed_and_verified_casualties(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        departed, message, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN, LI]})
        self.assertIsNotNone(departed)
        self.assertEqual(departed["status"], "已发车")
        self.assertEqual(receipt["实际接走_ids"], [CHEN, LI])
        self.assertEqual(receipt["实际占用座位"], 2)
        self.assertEqual(receipt["车辆可用座位"], 3)
        self.assertEqual(store.find("first_aid", CHEN)["签放状态"], "已上车")
        self.assertEqual(store.find("transport", AMB_THREE)["status"], "运输中")
        self.assertIn("实际接走 2 名伤员", message)

    def test_companion_is_included_in_receipt_and_occupies_seat(self):
        slip, _, _ = self.arrange(AMB_FOUR, [ZHOU], key="critical-four")
        departed, message, receipt = self.service.depart(slip["id"], {"boarded_ids": [ZHOU]})
        self.assertIsNotNone(departed)
        self.assertEqual(receipt["实际占用座位"], 2)
        self.assertEqual(len(receipt["实际接走"]), 2)
        types = {member["类型"] for member in receipt["实际接走"]}
        self.assertIn("伤员", types)
        self.assertIn("陪护", types)
        self.assertIn("1 名陪护", message)

    def test_unlisted_casualty_cannot_board(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        departed, _, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN, ZHOU]})
        self.assertIsNotNone(departed)
        self.assertEqual(receipt["实际接走_ids"], [CHEN])
        reasons = {entry["救治记录id"]: entry["原因"] for entry in receipt["未上车"]}
        self.assertIn(ZHOU, reasons)
        self.assertIn("未在乘车签放联列明", reasons[ZHOU])
        self.assertIn(LI, reasons)
        self.assertEqual(store.find("first_aid", ZHOU)["status"], "待确认")
        # 未上车的常规伤员继续留在救治待转送
        self.assertEqual(store.find("first_aid", LI)["status"], "待确认")
        self.assertIn(LI, self.pending())
        self.assertTrue(self.pending()[LI]["可安排"])

    def test_identity_must_be_verified(self):
        store.find("first_aid", CHEN)["身份核对"] = "待核对"
        slip, _, _ = self.arrange(AMB_THREE, [CHEN], key="identity")
        departed, message, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        self.assertIsNone(departed)
        self.assertIsNone(receipt)
        self.assertIn("没有任何伤员通过", message)
        self.assertEqual(store.find("first_aid", CHEN)["status"], "待确认")

    def test_unverified_casualty_is_left_behind_while_other_boards(self):
        store.find("first_aid", LI)["身份核对"] = "待核对"
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="identity-mixed")
        departed, _, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN, LI]})
        self.assertIsNotNone(departed)
        self.assertEqual(receipt["实际接走_ids"], [CHEN])
        reasons = {entry["救治记录id"]: entry["原因"] for entry in receipt["未上车"]}
        self.assertIn("身份未核对", reasons[LI])
        self.assertIn(LI, self.pending())

    def test_actual_departure_cannot_exceed_seats(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        departed, message, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN, LI, ZHOU]})
        # 周小峰未签放，不算实际乘车人，仍在 3 席内
        self.assertIsNotNone(departed)
        self.assertEqual(receipt["实际占用座位"], 2)
        self.assertLessEqual(receipt["实际占用座位"], receipt["车辆可用座位"])

    def test_departed_casualty_cannot_be_taken_by_another_vehicle(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN], key="batch-1")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        other, error, applied = self.arrange(AMB_FOUR, [CHEN], key="second-vehicle")
        self.assertFalse(applied)
        self.assertIsNone(other)
        self.assertIn("已随车辆", error)

    def test_repeat_departure_refused(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN], key="batch-1")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        again, message, receipt = self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        self.assertIsNone(again)
        self.assertIsNone(receipt)
        self.assertIn("已确认发车", message)

    def test_depart_with_no_signed_casualty_refused(self):
        # 全部候补的签放联没有可发车伤员
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI, ZHOU], key="three-select")
        wait_slip, _, _ = self.arrange(AMB_THREE, [ZHOU], key="critical-contend")
        self.assertEqual(wait_slip["status"], "候补待安排")
        departed, message, _ = self.service.depart(wait_slip["id"], {"boarded_ids": [ZHOU]})
        self.assertIsNone(departed)
        self.assertIn("没有可发车", message)


class TestMedicalReconciliation(MedicalTransferTestBase):
    """医疗班按原乘车签放联逐条核对回执，推进已转送、保留未上车与候补。"""

    def test_reconcile_transfers_boarded_and_keeps_waitlist(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI, ZHOU], key="three-select")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN, LI]})
        closed, message, receipt, applied = self.service.reconcile(slip["id"], {})
        self.assertTrue(applied)
        self.assertEqual(closed["status"], "已完成")
        self.assertEqual(store.find("first_aid", CHEN)["status"], "已转送")
        self.assertEqual(store.find("first_aid", LI)["status"], "已转送")
        self.assertEqual(store.find("first_aid", ZHOU)["status"], "待确认")
        self.assertEqual(receipt["已转送"][0]["转运去向"], "福州市第一医院")
        self.assertEqual(len(receipt["候补"]), 1)
        self.assertIn("接续照护", receipt["候补"][0])
        self.assertIn("2 人推进为已转送", message)
        # 候补伤员仍出现在待转送列表，可继续补传
        self.assertTrue(self.pending()[ZHOU]["可安排"])
        self.assertEqual(self.pending()[ZHOU]["候补"]["原因"], "车辆剩余席位不足（席位含陪护），已保留接续照护并进入候补")

    def test_partial_boarding_leaves_remaining_pending(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        closed, message, receipt, applied = self.service.reconcile(slip["id"], {})
        self.assertTrue(applied)
        self.assertEqual(store.find("first_aid", CHEN)["status"], "已转送")
        self.assertEqual(store.find("first_aid", LI)["status"], "待确认")
        self.assertEqual(len(receipt["仍待转送"]), 1)
        self.assertEqual(receipt["仍待转送"][0]["救治记录id"], LI)
        self.assertIn("1 人仍留待转送", message)
        # 未上车的伤员可以补传转送
        reslip, _, _ = self.arrange(AMB_FOUR, [LI], key="supplement")
        self.assertEqual(reslip["status"], "已签放")

    def test_reconcile_only_confirms_actually_boarded(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN, LI], key="batch-1")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        closed, message, receipt, applied = self.service.reconcile(slip["id"], {"confirmed_ids": [LI]})
        self.assertFalse(applied)
        self.assertIsNone(closed)
        self.assertIn("回执中未实际接走", message)
        self.assertEqual(store.find("first_aid", LI)["status"], "待确认")

    def test_reconcile_before_departure_refused(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN], key="batch-1")
        closed, message, receipt, applied = self.service.reconcile(slip["id"], {})
        self.assertFalse(applied)
        self.assertIsNone(closed)
        self.assertIn("尚未确认发车", message)

    def test_reconcile_is_idempotent(self):
        slip, _, _ = self.arrange(AMB_THREE, [CHEN], key="batch-1")
        self.service.depart(slip["id"], {"boarded_ids": [CHEN]})
        self.service.reconcile(slip["id"], {})
        again, message, receipt, applied = self.service.reconcile(slip["id"], {})
        self.assertFalse(applied)
        self.assertEqual(again["status"], "已完成")
        self.assertIn("重复提交未重复生效", message)
        self.assertEqual(store.find("first_aid", CHEN)["status"], "已转送")


class TestRoleBoundaries(MedicalTransferTestBase):
    """通用动作不能绕过签放流程。"""

    def test_first_aid_confirm_transfer_requires_slip_flow(self):
        entry, message = FirstAidService().run_action(CHEN, "确认转送")
        self.assertIsNone(entry)
        self.assertIn("乘车签放联", message)
        self.assertEqual(store.find("first_aid", CHEN)["status"], "待确认")

    def test_transport_confirm_departure_for_ambulance_requires_slip(self):
        entry, message = TransportService().run_action(AMB_THREE, "确认发车")
        self.assertIsNone(entry)
        self.assertIn("乘车签放联", message)
        self.assertEqual(store.find("transport", AMB_THREE)["status"], "待确认")

    def test_transport_cargo_still_uses_generic_action(self):
        entry, message = TransportService().run_action(1, "确认发车")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "运输中")

    def test_first_aid_other_actions_still_work(self):
        entry, _ = FirstAidService().run_action(CHEN, "出院登记")
        self.assertEqual(entry["status"], "已出院")


if __name__ == "__main__":
    unittest.main()
