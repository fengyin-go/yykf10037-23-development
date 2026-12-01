<template>
  <section class="page" data-module="medical-transfer">
    <header class="page-head">
      <div>
        <h2>伤员转运</h2>
        <p class="page-desc">
          医疗班从待转送记录批量安排伤员，为车组签发包含患者和陪护的乘车签放联；
          司机确认发车后逐条核对回执，未签放或未上车的人不当作已转送。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/first_aid">返回救治待转送</RouterLink>
      </div>
    </header>

    <p v-if="noticeMessage" class="notice-text" data-testid="transfer-notice">{{ noticeMessage }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="transfer-error">{{ errorMessage }}</p>

    <h3 class="section-title">待转送伤员 <span class="hint">已选 {{ selectedCasualtyIds.length }} 人，占 {{ selectedSeats }} 席</span></h3>
    <table class="data-table" data-testid="pending-table">
      <thead>
        <tr>
          <th>选择</th>
          <th>伤者姓名</th>
          <th>伤情类别</th>
          <th>伤情等级</th>
          <th>陪护</th>
          <th>占用座位</th>
          <th>身份核对</th>
          <th>接续照护</th>
          <th>状态</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="item in pending"
          :key="item.id"
          :data-testid="`pending-row-${item.id}`"
          :data-selectable="item.可安排 ? 'yes' : 'no'"
        >
          <td>
            <input
              type="checkbox"
              :data-testid="`select-${item.id}`"
              :checked="selectedCasualtyIds.includes(item.id)"
              :disabled="!item.可安排"
              @change="toggleCasualty(item)"
            />
          </td>
          <td>{{ item.伤者姓名 }}</td>
          <td>{{ item.伤情类别 }}</td>
          <td>{{ item.伤情等级 }}</td>
          <td>{{ companionLabel(item) }}</td>
          <td>{{ item.占用座位 }}</td>
          <td>{{ item.身份核对 }}</td>
          <td>{{ item.接续照护 }}</td>
          <td>
            <span v-if="!item.可安排" class="badge warn">{{ item.锁定原因 }}</span>
            <span v-else-if="item.候补" class="badge info">
              候补中：{{ item.候补.车辆编号 }} · {{ item.候补.原因 }}
            </span>
            <span v-else-if="item.另行安排签放联号" class="badge info">
              已另安排：{{ item.另行安排签放联号 }}
            </span>
            <span v-else class="badge ok">可安排</span>
          </td>
        </tr>
        <tr v-if="!pending.length">
          <td colspan="9" class="empty-state">暂无待转送伤员</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title">可安排转运车辆 <span class="hint">座位数含陪护</span></h3>
    <table class="data-table" data-testid="vehicle-table">
      <thead>
        <tr>
          <th>选择</th>
          <th>车辆编号</th>
          <th>车辆类型</th>
          <th>出发地点</th>
          <th>目的地</th>
          <th>驾驶员</th>
          <th>座位数</th>
          <th>已占用</th>
          <th>剩余</th>
          <th>调度状态</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="vehicle in vehicles" :key="vehicle.id" :data-testid="`vehicle-row-${vehicle.id}`">
          <td>
            <input
              type="radio"
              name="transfer-vehicle"
              :data-testid="`vehicle-${vehicle.id}`"
              :checked="selectedVehicleId === vehicle.id"
              :disabled="!vehicle.可安排"
              @change="selectVehicle(vehicle)"
            />
          </td>
          <td>{{ vehicle.车辆编号 }}</td>
          <td>{{ vehicle.车辆类型 }}</td>
          <td>{{ vehicle.出发地点 }}</td>
          <td>{{ vehicle.目的地 }}</td>
          <td>{{ vehicle.驾驶员 }}</td>
          <td>{{ vehicle.座位数 }}</td>
          <td>{{ vehicle.已占用座位 }}</td>
          <td>{{ vehicle.剩余座位 }}</td>
          <td>{{ vehicle.调度状态 }}</td>
        </tr>
        <tr v-if="!vehicles.length">
          <td colspan="10" class="empty-state">暂无可用转运车辆</td>
        </tr>
      </tbody>
    </table>

    <div class="arrange-bar">
      <label class="create-field">
        <span>本批提交批次号（重复提交只生效一次）</span>
        <input v-model="idempotencyKey" data-testid="idempotency-key" />
      </label>
      <label class="create-field">
        <span>安排说明</span>
        <input v-model="arrangeRemark" data-testid="arrange-remark" placeholder="可选" />
      </label>
      <button
        class="btn primary"
        type="button"
        data-testid="submit-arrange"
        :disabled="submitting || !selectedVehicleId || !selectedCasualtyIds.length"
        @click="submitArrange"
      >
        {{ submitting ? '提交中…' : '批量安排并签发乘车签放联' }}
      </button>
    </div>

    <h3 class="section-title">乘车签放联 <span class="hint">司机确认发车前把已核对身份的成员勾选为实际乘车</span></h3>
    <article v-for="slip in slips" :key="slip.id" class="slip-card" :data-testid="`slip-${slip.id}`">
      <div class="slip-head">
        <strong>{{ slip.乘车签放联号 }}</strong>
        <span class="badge" :data-testid="`slip-status-${slip.id}`">{{ slip.status }}</span>
        <span class="hint">
          {{ slip.车辆编号 }} · {{ slip.驾驶员 }} · 席位 {{ slip.已签放座位 }}/{{ slip.车辆座位数 }}
          <template v-if="slip.已上车座位"> · 已上车 {{ slip.已上车座位 }} 席</template>
        </span>
      </div>
      <table class="data-table compact">
        <thead>
          <tr>
            <th>成员</th>
            <th>姓名</th>
            <th>对应伤员</th>
            <th>占席</th>
            <th>身份核对</th>
            <th>签放状态</th>
            <th>上车状态</th>
            <th v-if="slip.status === '已签放'">实际乘车</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(member, index) in slip.成员明细" :key="`${member.类型}-${member.救治记录id}-${index}`">
            <td>{{ member.类型 }}</td>
            <td>{{ member.姓名 }}</td>
            <td>{{ member.对应伤员 }}</td>
            <td>{{ member.占用座位 }}</td>
            <td>{{ member.身份核对 }}</td>
            <td>{{ member.签放状态 }}</td>
            <td>{{ member.上车状态 }}</td>
            <td v-if="slip.status === '已签放'">
              <input
                v-if="member.类型 === '伤员'"
                type="checkbox"
                :data-testid="`board-${slip.id}-${member.救治记录id}`"
                :checked="boardedSelections[slip.id]?.includes(member.救治记录id)"
                @change="toggleBoarded(slip, member)"
              />
              <span v-else class="hint">随伤员</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="slip-foot">
        <span v-if="slip.status === '候补待安排'" class="hint">
          本联仅含候补伤员，保留接续照护，可另行安排其他车辆。
        </span>
        <button
          v-if="slip.status === '已签放'"
          class="btn primary"
          type="button"
          :data-testid="`depart-${slip.id}`"
          :disabled="workingSlip === slip.id"
          @click="submitDepart(slip)"
        >
          司机确认发车
        </button>
        <button
          v-if="slip.status === '已发车'"
          class="btn primary"
          type="button"
          :data-testid="`reconcile-${slip.id}`"
          :disabled="workingSlip === slip.id"
          @click="submitReconcile(slip.id)"
        >
          按原乘车联核对回执
        </button>
        <span v-if="slip.核对回执" class="hint">
          已核对：{{ slip.核对回执.已转送.length }} 人转送，{{ slip.核对回执.仍待转送.length }} 人仍待转送，{{ slip.核对回执.候补.length }} 人候补
        </span>
      </div>
    </article>
    <p v-if="!slips.length" class="empty-state">暂无乘车签放联，请先批量安排转运</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  arrangeTransfer,
  departTransfer,
  listPendingCasualties,
  listTransferSlips,
  listTransferVehicles,
  reconcileTransfer,
} from '@/api/medical-transfer'
import type { PendingCasualty, TransferSlip, TransferVehicle } from '@/api/medical-transfer'

const pending = ref<PendingCasualty[]>([])
const vehicles = ref<TransferVehicle[]>([])
const slips = ref<TransferSlip[]>([])
const selectedCasualtyIds = ref<number[]>([])
const selectedVehicleId = ref<number | null>(null)
const boardedSelections = ref<Record<number, number[]>>({})
const idempotencyKey = ref('')
const arrangeRemark = ref('')
const submitting = ref(false)
const workingSlip = ref<number | null>(null)
const errorMessage = ref('')
const noticeMessage = ref('')

const selectedVehicle = computed(() =>
  vehicles.value.find((vehicle) => vehicle.id === selectedVehicleId.value) ?? null,
)
const selectedSeats = computed(() =>
  pending.value
    .filter((item) => selectedCasualtyIds.value.includes(item.id))
    .reduce((total, item) => total + item.占用座位, 0),
)

function newIdempotencyKey(): string {
  const cryptoObj = globalThis.crypto
  if (cryptoObj && typeof cryptoObj.randomUUID === 'function') return cryptoObj.randomUUID()
  return `MED-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function companionLabel(item: PendingCasualty): string {
  if (!item.需要陪护) return '无需陪护'
  return `${item.陪护姓名 || '待登记'}（${item.陪护人数} 人）`
}

function selectVehicle(vehicle: TransferVehicle) {
  selectedVehicleId.value = vehicle.id
}

function toggleCasualty(item: PendingCasualty) {
  if (!item.可安排) return
  selectedCasualtyIds.value = selectedCasualtyIds.value.includes(item.id)
    ? selectedCasualtyIds.value.filter((id) => id !== item.id)
    : [...selectedCasualtyIds.value, item.id]
}

function toggleBoarded(slip: TransferSlip, member: { 救治记录id: number; 签放状态: string }) {
  if (member.签放状态 !== '已签放') return
  const current = boardedSelections.value[slip.id] ?? []
  boardedSelections.value[slip.id] = current.includes(member.救治记录id)
    ? current.filter((id) => id !== member.救治记录id)
    : [...current, member.救治记录id]
}

async function reload() {
  try {
    const [pendingItems, vehicleItems, slipItems] = await Promise.all([
      listPendingCasualties(),
      listTransferVehicles(),
      listTransferSlips(),
    ])
    pending.value = pendingItems
    vehicles.value = vehicleItems
    slips.value = slipItems
    selectedCasualtyIds.value = selectedCasualtyIds.value.filter((id) =>
      pendingItems.some((item) => item.id === id && item.可安排))
    const stillValidVehicle = vehicleItems.find(
      (item) => item.id === selectedVehicleId.value && item.可安排,
    )
    if (!stillValidVehicle) {
      const firstAvailable = vehicleItems.find((item) => item.可安排)
      selectedVehicleId.value = firstAvailable ? firstAvailable.id : null
    }
    for (const slip of slipItems) {
      const signedIds = slip.伤员
        .filter((member) => member.签放状态 === '已签放' && member.身份核对 === '已核对')
        .map((member) => member.救治记录id)
      const previous = boardedSelections.value[slip.id]
      boardedSelections.value[slip.id] = previous
        ? previous.filter((id) => signedIds.includes(id))
        : signedIds
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '转运数据读取失败'
  }
}

async function submitArrange() {
  if (!selectedVehicleId.value || !selectedCasualtyIds.value.length) return
  submitting.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  const batchKey = idempotencyKey.value.trim() || newIdempotencyKey()
  try {
    const result = await arrangeTransfer({
      vehicle_id: selectedVehicleId.value,
      casualty_ids: [...selectedCasualtyIds.value],
      idempotency_key: batchKey,
      remark: arrangeRemark.value.trim(),
    })
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    if (result.applied) {
      idempotencyKey.value = newIdempotencyKey()
      selectedCasualtyIds.value = []
    } else {
      idempotencyKey.value = batchKey
    }
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量安排失败'
  } finally {
    submitting.value = false
  }
}

async function submitDepart(slip: TransferSlip) {
  workingSlip.value = slip.id
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const boarded = boardedSelections.value[slip.id] ?? []
    const result = await departTransfer(slip.id, boarded)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认发车失败'
  } finally {
    workingSlip.value = null
  }
}

async function submitReconcile(slipId: number) {
  workingSlip.value = slipId
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await reconcileTransfer(slipId)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执核对失败'
  } finally {
    workingSlip.value = null
  }
}

onMounted(async () => {
  idempotencyKey.value = newIdempotencyKey()
  await reload()
})
</script>

<style scoped>
.section-title { margin: 20px 0 8px; font-size: 15px; }
.hint { color: var(--muted); font-size: 12px; font-weight: normal; }
.badge { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.info { background: #dbeafe; color: #1d4ed8; }
.badge.warn { background: #fef3c7; color: #92400e; }
.arrange-bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin: 12px 0; }
.arrange-bar .create-field { margin-bottom: 0; }
.slip-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 12px; }
.slip-head { display: flex; gap: 10px; align-items: center; margin-bottom: 8px; }
.slip-foot { display: flex; gap: 10px; align-items: center; margin-top: 8px; }
.data-table.compact th, .data-table.compact td { padding: 4px 8px; }
.notice-text { color: #166534; }
</style>
