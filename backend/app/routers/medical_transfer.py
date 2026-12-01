"""伤员转运路由：待转送批量安排、乘车签放联、车组发车核验与医疗回执核对。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from app.services.medical_transfer import MedicalTransferService

router = APIRouter(prefix="/api/medical-transfer", tags=["伤员转运"])

service = MedicalTransferService()


def _require_slip(slip_id: int) -> dict[str, Any]:
    slip = service.get_slip(slip_id)
    if slip is None:
        raise HTTPException(status_code=404, detail=f"乘车签放联 {slip_id} 不存在")
    return slip


@router.get("/pending")
def read_pending() -> dict[str, Any]:
    """医疗待转送列表：待确认伤员，附席位占用、锁定与候补信息。"""
    items = service.pending_casualties()
    return {"items": items, "total": len(items)}


@router.get("/vehicles")
def read_vehicles() -> dict[str, Any]:
    """可安排转运的救护车及剩余席位（席位含陪护）。"""
    items = service.vehicles()
    return {"items": items, "total": len(items)}


@router.get("/slips")
def read_slips(
    vehicle_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """乘车签放联列表。"""
    items = service.list_slips(vehicle_id=vehicle_id, status=status)
    return {"items": items, "total": len(items)}


@router.get("/slips/{slip_id}")
def read_slip(slip_id: int) -> dict[str, Any]:
    return _require_slip(slip_id)


@router.post("/slips")
def arrange_slips(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """从待转送记录批量安排转运并签发乘车签放联。

    payload: { vehicle_id, casualty_ids: [...], idempotency_key?, remark?, submitter? }
    """
    slip, message, applied = service.batch_arrange(payload)
    if slip is None:
        return {"ok": False, "message": message, "entry": None, "applied": False}
    return {"ok": True, "message": message, "entry": slip, "applied": applied}


@router.post("/slips/{slip_id}/depart")
def depart_slip(slip_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """司机确认发车：逐条核对签放联和身份，回传实际接走成员。

    payload: { boarded_ids: [...] }
    """
    slip, message, receipt = service.depart(slip_id, payload)
    if slip is None:
        return {"ok": False, "message": message, "entry": None, "receipt": None}
    return {"ok": True, "message": message, "entry": slip, "receipt": receipt}


@router.post("/slips/{slip_id}/reconcile")
def reconcile_slip(slip_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """医疗班按原乘车签放联逐条核对回执，推进已接走伤员并保留候补。

    payload: { confirmed_ids?: [...] }
    """
    slip, message, receipt, applied = service.reconcile(slip_id, payload)
    if slip is None:
        return {"ok": False, "message": message, "entry": None, "receipt": None, "applied": False}
    return {"ok": True, "message": message, "entry": slip, "receipt": receipt, "applied": applied}
