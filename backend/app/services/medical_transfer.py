"""医疗转运领域服务：批量安排待转送伤员、签发乘车签放联、车组发车核验与医疗回执核对。

数据流：
- 医疗班从 first_aid 的待转送（待确认）记录多选伤员，按车辆席位批量签放；
- 每辆车的席位包含陪护，安排时按提交顺序占用席位，席位不足的伤员进入候补并保留接续照护；
- 车组司机逐条核对签放联与身份，只接走签放联列明且身份已核对的伤员；
- 医疗班依据司机回执逐个核对，已接走的推进为已转送，未上车/候补的继续留在待转送。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

MODULE = "medical_transfer"
TRANSFER_VEHICLE_USE = "伤员转运"
ACTIVE_SLIP_STATUSES = ("待签放", "已签放")
DEPARTED_SLIP_STATUS = "已发车"
CLOSED_SLIP_STATUS = "已完成"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_transfer_vehicle(vehicle: dict[str, Any] | None) -> bool:
    if not vehicle:
        return False
    return (
        str(vehicle.get("车辆用途", "")).strip() == TRANSFER_VEHICLE_USE
        or "救护车" in str(vehicle.get("车辆类型", ""))
    )


def _needs_companion(casualty: dict[str, Any]) -> bool:
    return str(casualty.get("需要陪护", "")).strip() in {"是", "需要", "1", "true", "True"}


def _companion_count(casualty: dict[str, Any]) -> int:
    if not _needs_companion(casualty):
        return 0
    return max(1, _as_int(casualty.get("陪护人数"), 1))


def _seat_cost(casualty: dict[str, Any]) -> int:
    """一名伤员的占席数：本人 1 席 + 必须随行的陪护。"""
    return 1 + _companion_count(casualty)


def _identity(casualty: dict[str, Any]) -> str:
    return str(casualty.get("身份核对") or "待核对").strip() or "待核对"


def _continuity(casualty: dict[str, Any]) -> str:
    staff = str(casualty.get("救治人员") or "医疗班").strip()
    measure = str(casualty.get("救治措施") or "维持现场救治").strip()
    destination = str(casualty.get("转运去向") or "待确定").strip()
    return f"{staff}继续{measure}，转运去向{destination}"


class MedicalTransferService(BaseModuleService):
    MODULE = MODULE
    ENTITY = "转运乘车单"
    OPERATION_TERM = "乘车签放"
    LIST_FIELDS = [
        "乘车签放联号", "车辆编号", "车辆类型", "车辆座位数",
        "已签放座位", "已上车座位", "候补人数", "安排状态", "备注说明",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["候补待安排", "已签放", "已发车", "已完成"]

    # ---- 查询 ---------------------------------------------------------

    def _slips(self) -> list[dict[str, Any]]:
        return store.rows(MODULE)

    def _locked_casualties(self) -> dict[int, str]:
        """返回当前不可再次安排的伤员及锁定原因。"""
        locks: dict[int, str] = {}
        for slip in self._slips():
            status = slip.get("status")
            if status in ACTIVE_SLIP_STATUSES:
                for member in slip.get("伤员", []):
                    if member.get("签放状态") == "已签放":
                        locks[int(member["救治记录id"])] = (
                            f"已签放在乘车签放联 {slip.get('乘车签放联号')}，等待车组核验")
            elif status == DEPARTED_SLIP_STATUS:
                for member in slip.get("伤员", []):
                    if member.get("上车状态") == "已上车":
                        locks[int(member["救治记录id"])] = (
                            f"已随车辆 {slip.get('车辆编号')} 发车，等待医疗回执核对")
        return locks

    def _waitlisted(self) -> dict[int, dict[str, Any]]:
        """返回仍在候补中的伤员信息，取最近一张签放联上的候补记录。"""
        result: dict[int, dict[str, Any]] = {}
        for slip in self._slips():
            for candidate in slip.get("候补", []):
                if candidate.get("候补状态") == "已另行安排":
                    continue
                casualty_id = int(candidate["救治记录id"])
                result[casualty_id] = {
                    "签放联号": slip.get("乘车签放联号"),
                    "车辆编号": slip.get("车辆编号"),
                    "原因": candidate.get("候补原因", ""),
                    "接续照护": candidate.get("接续照护", ""),
                }
        return result

    def pending_casualties(self) -> list[dict[str, Any]]:
        """待转送列表：仍为待确认的伤员，附带席位、锁定和候补信息。"""
        locks = self._locked_casualties()
        waitlist = self._waitlisted()
        items: list[dict[str, Any]] = []
        for row in store.rows("first_aid"):
            if row.get("status") != "待确认":
                continue
            casualty_id = int(row["id"])
            items.append({
                "id": casualty_id,
                "伤者姓名": row.get("伤者姓名", ""),
                "伤情类别": row.get("伤情类别", ""),
                "伤情等级": row.get("伤情等级") or "常规",
                "需要陪护": _needs_companion(row),
                "陪护人数": _companion_count(row),
                "陪护姓名": row.get("陪护姓名", ""),
                "占用座位": _seat_cost(row),
                "身份核对": _identity(row),
                "救治人员": row.get("救治人员", ""),
                "救治措施": row.get("救治措施", ""),
                "转运去向": row.get("转运去向", ""),
                "接续照护": _continuity(row),
                "备注说明": row.get("备注说明", ""),
                "可安排": casualty_id not in locks,
                "锁定原因": locks.get(casualty_id, ""),
                "候补": waitlist.get(casualty_id),
                "另行安排签放联号": (
                    row.get("乘车签放联号")
                    if row.get("签放状态") == "已签放" else ""
                ),
            })
        return items

    def _used_seats(self, vehicle_id: int, exclude_slip_id: int | None = None) -> int:
        """车辆已被占用的席位：签放联在途时按已签放，发车后按实际上车。"""
        used = 0
        for slip in self._slips():
            if int(slip.get("车辆id", 0)) != vehicle_id:
                continue
            if exclude_slip_id is not None and int(slip.get("id", 0)) == exclude_slip_id:
                continue
            status = slip.get("status")
            if status in ACTIVE_SLIP_STATUSES:
                used += sum(
                    _as_int(member.get("占用座位"))
                    for member in slip.get("伤员", [])
                    if member.get("签放状态") == "已签放"
                )
            elif status == DEPARTED_SLIP_STATUS:
                used += sum(
                    _as_int(member.get("占用座位"))
                    for member in slip.get("伤员", [])
                    if member.get("上车状态") == "已上车"
                )
        return used

    def vehicles(self) -> list[dict[str, Any]]:
        """可安排转运的车辆及剩余席位。"""
        items: list[dict[str, Any]] = []
        for vehicle in store.rows("transport"):
            if not _is_transfer_vehicle(vehicle):
                continue
            seats = _as_int(vehicle.get("座位数"))
            occupied = self._used_seats(int(vehicle["id"]))
            remaining = max(0, seats - occupied)
            status = str(vehicle.get("status", ""))
            items.append({
                "id": int(vehicle["id"]),
                "车辆编号": vehicle.get("车辆编号", ""),
                "车辆类型": vehicle.get("车辆类型", ""),
                "出发地点": vehicle.get("出发地点", ""),
                "目的地": vehicle.get("目的地", ""),
                "驾驶员": vehicle.get("驾驶员", ""),
                "座位数": seats,
                "已占用座位": occupied,
                "剩余座位": remaining,
                "调度状态": status,
                "可安排": seats > 0 and status in {"草稿", "待确认"} and remaining > 0,
            })
        return items

    def list_slips(
        self,
        *,
        vehicle_id: int | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        slips = list(self._slips())
        if vehicle_id is not None:
            slips = [s for s in slips if int(s.get("车辆id", 0)) == vehicle_id]
        if status:
            slips = [s for s in slips if s.get("status") == status]
        slips.sort(key=lambda item: int(item.get("id", 0)), reverse=True)
        return [self._serialize_slip(slip) for slip in slips]

    def get_slip(self, slip_id: int) -> dict[str, Any] | None:
        slip = store.find(MODULE, slip_id)
        return self._serialize_slip(slip) if slip else None

    def _serialize_slip(self, slip: dict[str, Any]) -> dict[str, Any]:
        result = dict(slip)
        members: list[dict[str, Any]] = []
        for member in slip.get("伤员", []):
            members.append({
                "类型": "伤员",
                "救治记录id": member["救治记录id"],
                "姓名": member.get("姓名", ""),
                "对应伤员": member.get("姓名", ""),
                "占用座位": 1,
                "需要陪护": member.get("需要陪护", False),
                "陪护姓名": member.get("陪护姓名", ""),
                "陪护人数": _as_int(member.get("陪护人数")),
                "身份核对": member.get("身份核对", "待核对"),
                "签放状态": member.get("签放状态", ""),
                "上车状态": member.get("上车状态", ""),
            })
            companion_name = str(member.get("陪护姓名") or "").strip()
            if _as_int(member.get("陪护人数")) > 0 and companion_name:
                members.append({
                    "类型": "陪护",
                    "救治记录id": member["救治记录id"],
                    "姓名": companion_name,
                    "对应伤员": member.get("姓名", ""),
                    "占用座位": _as_int(member.get("陪护人数")),
                    "身份核对": "随行登记",
                    "签放状态": member.get("签放状态", ""),
                    "上车状态": member.get("上车状态", ""),
                })
        for candidate in slip.get("候补", []):
            members.append({
                "类型": "候补伤员",
                "救治记录id": candidate["救治记录id"],
                "姓名": candidate.get("姓名", ""),
                "对应伤员": candidate.get("姓名", ""),
                "占用座位": _as_int(candidate.get("占用座位")),
                "需要陪护": candidate.get("需要陪护", False),
                "陪护姓名": candidate.get("陪护姓名", ""),
                "身份核对": candidate.get("身份核对", "待核对"),
                "签放状态": "候补",
                "上车状态": "未安排",
                "候补原因": candidate.get("候补原因", ""),
                "接续照护": candidate.get("接续照护", ""),
            })
        result["成员明细"] = members
        result["候补人数"] = len(slip.get("候补", []))
        return result

    # ---- 批量签发 -----------------------------------------------------

    def _next_slip_id(self) -> int:
        return max((int(row.get("id", 0)) for row in self._slips()), default=0) + 1

    def _find_by_idempotency(self, key: str) -> dict[str, Any] | None:
        if not key:
            return None
        for slip in self._slips():
            if slip.get("提交批次号") == key:
                return slip
        return None

    def _build_member(self, casualty: dict[str, Any], *, signed: bool, reason: str = "") -> dict[str, Any]:
        member = {
            "救治记录id": int(casualty["id"]),
            "姓名": casualty.get("伤者姓名", ""),
            "伤情类别": casualty.get("伤情类别", ""),
            "伤情等级": casualty.get("伤情等级") or "常规",
            "需要陪护": _needs_companion(casualty),
            "陪护人数": _companion_count(casualty),
            "陪护姓名": casualty.get("陪护姓名", ""),
            "占用座位": _seat_cost(casualty),
            "身份核对": _identity(casualty),
            "签放状态": "已签放" if signed else "候补",
            "上车状态": "待发车" if signed else "未安排",
            "接续照护": _continuity(casualty),
        }
        if reason:
            member["候补原因"] = reason
            member["候补状态"] = "候补待安排"
        return member

    def _mark_waitlist_resolved(self, casualty_ids: set[int], slip_no: str) -> None:
        for slip in self._slips():
            for candidate in slip.get("候补", []):
                if int(candidate["救治记录id"]) in casualty_ids and candidate.get("候补状态") != "已另行安排":
                    candidate["候补状态"] = "已另行安排"
                    candidate["另行安排签放联"] = slip_no
            # 候补全部另有安排后，原签放联不再有待办事项。
            if (
                slip.get("status") == "候补待安排"
                and slip.get("候补")
                and all(c.get("候补状态") == "已另行安排" for c in slip["候补"])
            ):
                slip["status"] = CLOSED_SLIP_STATUS
                slip["pending"] = False

    def batch_arrange(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str, bool]:
        """批量安排转运并签发乘车签放联。

        返回 (签放联, 说明, 是否本次生效)。相同幂等键重复提交只生效一次。
        """
        vehicle_id = _as_int(payload.get("vehicle_id"))
        casualty_ids = sorted({_as_int(value) for value in payload.get("casualty_ids", []) if _as_int(value)})
        idempotency_key = str(payload.get("idempotency_key") or "").strip()
        remark = str(payload.get("remark") or "").strip()

        if not casualty_ids:
            return None, "请至少选择一位待转送伤员", False

        existing = self._find_by_idempotency(idempotency_key)
        if existing is not None:
            slip = self._serialize_slip(existing)
            return slip, f"重复提交已忽略，沿用原乘车签放联 {slip['乘车签放联号']}", False

        vehicle = store.find("transport", vehicle_id)
        if vehicle is None:
            return None, f"车辆 {vehicle_id} 不存在", False
        if not _is_transfer_vehicle(vehicle):
            return None, f"车辆 {vehicle.get('车辆编号', vehicle_id)} 不是伤员转运车辆", False
        seats = _as_int(vehicle.get("座位数"))
        if seats <= 0:
            return None, f"车辆 {vehicle.get('车辆编号', vehicle_id)} 未登记可用座位数", False
        if str(vehicle.get("status")) in {"运输中", "已完成"}:
            return None, f"车辆 {vehicle.get('车辆编号', vehicle_id)} 已发车或已完成运输，不能再次安排", False

        remaining = seats - self._used_seats(vehicle_id)
        locks = self._locked_casualties()
        errors: list[str] = []
        casualties: list[dict[str, Any]] = []
        for casualty_id in casualty_ids:
            casualty = store.find("first_aid", casualty_id)
            if casualty is None:
                errors.append(f"伤员 {casualty_id} 不存在")
                continue
            if casualty.get("status") != "待确认":
                errors.append(f"伤员 {casualty.get('伤者姓名', casualty_id)} 不在待转送状态")
                continue
            if casualty_id in locks:
                errors.append(f"伤员 {casualty.get('伤者姓名', casualty_id)} {locks[casualty_id]}")
                continue
            if _needs_companion(casualty) and not str(casualty.get("陪护姓名") or "").strip():
                errors.append(f"伤员 {casualty.get('伤者姓名', casualty_id)} 为必须陪护伤员，未登记陪护姓名")
                continue
            casualties.append(casualty)

        if errors:
            return None, "；".join(errors), False

        signed: list[dict[str, Any]] = []
        waitlisted: list[dict[str, Any]] = []
        used = 0
        for casualty in casualties:
            cost = _seat_cost(casualty)
            if used + cost <= remaining:
                used += cost
                signed.append(self._build_member(casualty, signed=True))
            else:
                reason = "车辆剩余席位不足（席位含陪护），已保留接续照护并进入候补"
                waitlisted.append(self._build_member(casualty, signed=False, reason=reason))

        slip_id = self._next_slip_id()
        slip_no = f"SIGN-{datetime.now().strftime('%Y%m%d')}-{slip_id:03d}"
        status = "已签放" if signed else "候补待安排"
        slip = {
            "id": slip_id,
            "status": status,
            "pending": True,
            "abnormal": False,
            "disaster_event_id": casualties[0].get("disaster_event_id") if casualties else None,
            "乘车签放联号": slip_no,
            "车辆id": vehicle_id,
            "车辆编号": vehicle.get("车辆编号", ""),
            "车辆类型": vehicle.get("车辆类型", ""),
            "车辆座位数": seats,
            "出发地点": vehicle.get("出发地点", ""),
            "目的地": vehicle.get("目的地", ""),
            "驾驶员": vehicle.get("驾驶员", ""),
            "调度状态": "待发车",
            "提交批次号": idempotency_key,
            "提交时间": _now(),
            "提交人": str(payload.get("submitter") or "医疗班"),
            "席位数": seats,
            "已签放座位": used,
            "已上车座位": 0,
            "伤员": signed,
            "候补": waitlisted,
            "发车回执": None,
            "核对回执": None,
            "备注说明": remark or "从待转送记录批量签发乘车签放联",
        }
        self._slips().append(slip)
        for member in signed:
            casualty = store.find("first_aid", int(member["救治记录id"]))
            if casualty is not None:
                casualty["签放状态"] = "已签放"
                casualty["乘车签放联号"] = slip_no
                casualty["签放车辆"] = slip["车辆编号"]
        if signed:
            self._mark_waitlist_resolved({int(m["救治记录id"]) for m in signed}, slip_no)

        message = f"已签发乘车签放联 {slip_no}：签放 {len(signed)} 人，占 {used}/{seats} 席"
        if waitlisted:
            message += f"；{len(waitlisted)} 人因席位不足进入候补并保留接续照护"
        return self._serialize_slip(slip), message, True

    # ---- 车组发车核验 -------------------------------------------------

    def depart(self, slip_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        """司机确认发车：逐条核对签放联列明与身份，只接走实际确认的伤员。"""
        slip = store.find(MODULE, slip_id)
        if slip is None:
            return None, f"乘车签放联 {slip_id} 不存在", None
        status = slip.get("status")
        if status == CLOSED_SLIP_STATUS:
            return None, "该乘车签放联已完成回执核对，不能再次发车", None
        if status == DEPARTED_SLIP_STATUS:
            return None, "该乘车签放联已确认发车，不能重复发车", None
        if status not in ACTIVE_SLIP_STATUSES:
            return None, "该乘车签放联没有可发车的签放伤员", None

        requested = {_as_int(value) for value in payload.get("boarded_ids", []) if _as_int(value)}
        signed_members = [m for m in slip.get("伤员", []) if m.get("签放状态") == "已签放"]
        signed_ids = {int(m["救治记录id"]) for m in signed_members}
        unlisted_ids = requested - signed_ids
        not_boarded: list[dict[str, Any]] = []
        actual_members: list[dict[str, Any]] = []
        actual_ids: list[int] = []
        occupied = 0

        for casualty_id in sorted(unlisted_ids):
            casualty = store.find("first_aid", casualty_id)
            name = casualty.get("伤者姓名") if casualty else f"伤员 {casualty_id}"
            not_boarded.append({
                "救治记录id": casualty_id, "姓名": name,
                "原因": "未在乘车签放联列明，司机不能接走",
            })

        for member in signed_members:
            casualty_id = int(member["救治记录id"])
            casualty = store.find("first_aid", casualty_id)
            live_identity = _identity(casualty or member)
            if casualty_id not in requested:
                not_boarded.append({
                    "救治记录id": casualty_id, "姓名": member.get("姓名", ""),
                    "原因": "司机确认未接走，继续留在救治待转送",
                })
                continue
            if live_identity != "已核对" or member.get("身份核对") != "已核对":
                not_boarded.append({
                    "救治记录id": casualty_id, "姓名": member.get("姓名", ""),
                    "原因": "身份未核对，不能随车转运",
                })
                continue

            member["上车状态"] = "已上车"
            actual_ids.append(casualty_id)
            actual_members.append({
                "类型": "伤员", "救治记录id": casualty_id,
                "姓名": member.get("姓名", ""), "占用座位": 1,
            })
            occupied += 1
            if _as_int(member.get("陪护人数")) > 0 and str(member.get("陪护姓名") or "").strip():
                companion_name = str(member["陪护姓名"]).strip()
                actual_members.append({
                    "类型": "陪护", "救治记录id": casualty_id,
                    "姓名": companion_name, "对应伤员": member.get("姓名", ""),
                    "占用座位": _as_int(member.get("陪护人数")),
                })
                occupied += _as_int(member.get("陪护人数"))

        shipped_members = [m for m in signed_members if m.get("上车状态") == "已上车"]
        for member in signed_members:
            if member.get("上车状态") != "已上车":
                member["上车状态"] = "未上车"

        if not actual_ids:
            for member in signed_members:
                member["上车状态"] = "待发车"
            return None, "没有任何伤员通过乘车签放联核验并上车，车辆不能发车", None

        seats = _as_int(slip.get("车辆座位数"))
        other_used = self._used_seats(int(slip.get("车辆id", 0)), exclude_slip_id=slip_id)
        if occupied > seats or other_used + occupied > seats:
            for member in signed_members:
                member["上车状态"] = "待发车"
            return None, f"实际乘车占用 {occupied} 席（含陪护），超出车辆可用座位 {seats} 席", None

        slip["已上车座位"] = occupied
        slip["status"] = DEPARTED_SLIP_STATUS
        slip["调度状态"] = "已发车"
        slip["发车时间"] = _now()
        slip["发车回执"] = {
            "时间": slip["发车时间"],
            "实际接走": actual_members,
            "实际接走_ids": actual_ids,
            "实际占用座位": occupied,
            "车辆可用座位": seats,
            "未上车": not_boarded,
        }

        vehicle = store.find("transport", int(slip.get("车辆id", 0)))
        if vehicle is not None:
            vehicle["status"] = "运输中"
            vehicle["调度状态"] = "运输中"
            vehicle["pending"] = False

        for member in slip.get("伤员", []):
            casualty = store.find("first_aid", int(member["救治记录id"]))
            if casualty is None:
                continue
            if member.get("上车状态") == "已上车":
                casualty["签放状态"] = "已上车"
                casualty["实际转运车辆"] = slip.get("车辆编号")
            elif member.get("签放状态") == "已签放":
                casualty["签放状态"] = "待转送"
                casualty["未上车原因"] = "司机确认未接走，留在救治待转送"

        message = (
            f"车辆 {slip.get('车辆编号')} 已确认发车：实际接走 {len(actual_ids)} 名伤员、"
            f"{len(actual_members) - len(actual_ids)} 名陪护，占 {occupied}/{seats} 席"
        )
        if not_boarded:
            message += f"；{len(not_boarded)} 人未上车，继续留在救治待转送"
        return self._serialize_slip(slip), message, slip["发车回执"]

    # ---- 医疗回执核对 -------------------------------------------------

    def reconcile(self, slip_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None, bool]:
        """医疗班逐条核对司机回执：推进已接走伤员，保留未上车和候补。"""
        slip = store.find(MODULE, slip_id)
        if slip is None:
            return None, f"乘车签放联 {slip_id} 不存在", None, False
        if slip.get("status") == CLOSED_SLIP_STATUS:
            return self._serialize_slip(slip), "该乘车签放联已核对，重复提交未重复生效", slip.get("核对回执"), False
        if slip.get("status") != DEPARTED_SLIP_STATUS:
            return None, "车辆尚未确认发车，不能进行回执核对", None, False

        receipt = slip.get("发车回执") or {}
        actual_ids = {int(value) for value in receipt.get("实际接走_ids", [])}
        confirmed_payload = payload.get("confirmed_ids")
        if confirmed_payload is None:
            confirmed_ids = actual_ids
        else:
            confirmed_ids = {_as_int(value) for value in confirmed_payload if _as_int(value)}
            if not confirmed_ids.issubset(actual_ids):
                return None, "核对名单包含回执中未实际接走的伤员，请按原乘车签放联逐条核对", None, False

        transferred: list[dict[str, Any]] = []
        still_pending: list[dict[str, Any]] = []
        waiting: list[dict[str, Any]] = []
        slip_no = slip.get("乘车签放联号")

        for member in slip.get("伤员", []):
            casualty_id = int(member["救治记录id"])
            casualty = store.find("first_aid", casualty_id)
            name = member.get("姓名", "")
            if member.get("上车状态") == "已上车" and casualty_id in confirmed_ids:
                if casualty is not None:
                    casualty["status"] = "已转送"
                    casualty["pending"] = False
                    casualty["abnormal"] = False
                    casualty["转运去向"] = slip.get("目的地") or casualty.get("转运去向")
                    casualty["实际转运车辆"] = slip.get("车辆编号")
                    casualty["乘车签放联号"] = slip_no
                    casualty["转运时间"] = receipt.get("时间", _now())
                    casualty["签放状态"] = "已转送"
                    casualty.pop("候补状态", None)
                    casualty.pop("候补原因", None)
                transferred.append({"救治记录id": casualty_id, "姓名": name, "转运去向": slip.get("目的地")})
            elif member.get("上车状态") == "已上车":
                still_pending.append({"救治记录id": casualty_id, "姓名": name, "原因": "回执已核对但医疗未确认接收"})
            else:
                if casualty is not None and casualty.get("status") == "待确认":
                    casualty["pending"] = True
                still_pending.append({
                    "救治记录id": casualty_id, "姓名": name,
                    "原因": member.get("备注") or "司机未接走，继续留在救治待转送",
                })

        for candidate in slip.get("候补", []):
            casualty_id = int(candidate["救治记录id"])
            casualty = store.find("first_aid", casualty_id)
            name = candidate.get("姓名", "")
            if casualty is not None and casualty.get("status") == "待确认":
                casualty["候补状态"] = "候补待安排"
                casualty["候补原因"] = candidate.get("候补原因", "席位不足")
                casualty["接续照护"] = candidate.get("接续照护", _continuity(casualty))
                casualty["候补来源签放联"] = slip_no
            waiting.append({
                "救治记录id": casualty_id, "姓名": name,
                "接续照护": candidate.get("接续照护", ""),
                "原因": candidate.get("候补原因", "席位不足"),
                "候补状态": candidate.get("候补状态", "候补待安排"),
            })

        result = {
            "时间": _now(),
            "签放联号": slip_no,
            "已转送": transferred,
            "仍待转送": still_pending,
            "候补": waiting,
            "未上车": receipt.get("未上车", []),
        }
        slip["status"] = CLOSED_SLIP_STATUS
        slip["pending"] = False
        slip["核对回执"] = result

        message = f"回执核对完成：{len(transferred)} 人推进为已转送"
        if still_pending:
            message += f"，{len(still_pending)} 人仍留待转送"
        if waiting:
            message += f"，{len(waiting)} 人保留候补"
        return self._serialize_slip(slip), message, result, True

    # 通用动作不用于乘车签放联；状态只通过批量签发、发车核验和回执核对推进。
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return None, f"动作「{action}」不能直接用于{self.ENTITY}，请按乘车签放流程办理"

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return None, [self.ENTITY]
