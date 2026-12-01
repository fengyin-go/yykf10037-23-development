import { request } from './client'

export type PendingCasualty = {
  id: number
  伤者姓名: string
  伤情类别: string
  伤情等级: string
  需要陪护: boolean
  陪护人数: number
  陪护姓名: string
  占用座位: number
  身份核对: string
  救治人员: string
  救治措施: string
  转运去向: string
  接续照护: string
  备注说明: string
  可安排: boolean
  锁定原因: string
  候补: null | {
    签放联号: string
    车辆编号: string
    原因: string
    接续照护: string
  }
  另行安排签放联号: string
}

export type TransferVehicle = {
  id: number
  车辆编号: string
  车辆类型: string
  出发地点: string
  目的地: string
  驾驶员: string
  座位数: number
  已占用座位: number
  剩余座位: number
  调度状态: string
  可安排: boolean
}

export type SlipMember = {
  类型: string
  救治记录id: number
  姓名: string
  对应伤员: string
  占用座位: number
  需要陪护?: boolean
  陪护姓名?: string
  陪护人数?: number
  身份核对: string
  签放状态: string
  上车状态: string
  候补原因?: string
  接续照护?: string
}

export type TransferSlip = {
  id: number
  status: string
  乘车签放联号: string
  车辆id: number
  车辆编号: string
  车辆类型: string
  车辆座位数: number
  已签放座位: number
  已上车座位: number
  候补人数: number
  出发地点: string
  目的地: string
  驾驶员: string
  调度状态: string
  提交批次号: string
  提交时间: string
  提交人: string
  备注说明: string
  成员明细: SlipMember[]
  伤员: Array<{
    救治记录id: number
    姓名: string
    占用座位: number
    陪护人数: number
    陪护姓名: string
    身份核对: string
    签放状态: string
    上车状态: string
  }>
  候补: Array<{ 救治记录id: number; 姓名: string; 候补原因: string; 接续照护: string; 候补状态: string }>
  发车回执: null | DepartureReceipt
  核对回执: null | ReconcileReceipt
}

export type DepartureMember = {
  类型: string
  救治记录id: number
  姓名: string
  对应伤员?: string
  占用座位: number
}

export type DepartureReceipt = {
  时间: string
  实际接走: DepartureMember[]
  实际接走_ids: number[]
  实际占用座位: number
  车辆可用座位: number
  未上车: Array<{ 救治记录id: number; 姓名: string; 原因: string }>
}

export type ReconcileReceipt = {
  时间: string
  签放联号: string
  已转送: Array<{ 救治记录id: number; 姓名: string; 转运去向: string }>
  仍待转送: Array<{ 救治记录id: number; 姓名: string; 原因: string }>
  候补: Array<{ 救治记录id: number; 姓名: string; 接续照护: string; 原因: string; 候补状态?: string }>
  未上车: Array<{ 救治记录id: number; 姓名: string; 原因: string }>
}

export type TransferActionResult = {
  ok: boolean
  message: string
  entry: TransferSlip | null
  receipt?: DepartureReceipt | ReconcileReceipt | null
  applied?: boolean
}

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error((payload && payload.detail) || fallback)
  }
  return payload as T
}

export async function listPendingCasualties(): Promise<PendingCasualty[]> {
  const payload = await readJson<{ items: PendingCasualty[] }>(
    await request('/api/medical-transfer/pending'),
    '待转送列表读取失败',
  )
  return payload.items
}

export async function listTransferVehicles(): Promise<TransferVehicle[]> {
  const payload = await readJson<{ items: TransferVehicle[] }>(
    await request('/api/medical-transfer/vehicles'),
    '车辆席位读取失败',
  )
  return payload.items
}

export async function listTransferSlips(): Promise<TransferSlip[]> {
  const payload = await readJson<{ items: TransferSlip[] }>(
    await request('/api/medical-transfer/slips'),
    '乘车签放联读取失败',
  )
  return payload.items
}

export async function arrangeTransfer(payload: {
  vehicle_id: number
  casualty_ids: number[]
  idempotency_key: string
  remark?: string
}): Promise<TransferActionResult> {
  const response = await request('/api/medical-transfer/slips', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await readJson<TransferActionResult>(response, '批量安排转运失败')
}

export async function departTransfer(
  slipId: number,
  boardedIds: number[],
): Promise<TransferActionResult> {
  const response = await request(`/api/medical-transfer/slips/${slipId}/depart`, {
    method: 'POST',
    body: JSON.stringify({ boarded_ids: boardedIds }),
  })
  return await readJson<TransferActionResult>(response, '车组确认发车失败')
}

export async function reconcileTransfer(
  slipId: number,
  confirmedIds?: number[],
): Promise<TransferActionResult> {
  const response = await request(`/api/medical-transfer/slips/${slipId}/reconcile`, {
    method: 'POST',
    body: JSON.stringify(confirmedIds ? { confirmed_ids: confirmedIds } : {}),
  })
  return await readJson<TransferActionResult>(response, '医疗回执核对失败')
}
