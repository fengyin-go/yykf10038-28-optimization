<template>
  <section class="page" data-testid="forensics-page">
    <header class="page-head">
      <div>
        <h2>违法线索弱网补充取证</h2>
        <p class="page-desc">
          位置说明与照片在原线索上分片补交、逐件出具接收回执；缺图由突发事件值班组凭临时处置受理联续办，
          材料齐备后正式接收组到场接防。断线重试始终回到同一条线索，不另开新线索。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn ghost" to="/illegal_clue">返回违法线索清单</RouterLink>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="loadClues">
      <label class="filter-item">
        <span>选择线索（原线索补交，不另开）</span>
        <select v-model.number="clueId" data-testid="clue-select" @change="loadReview">
          <option v-for="row in clues" :key="String(row.id)" :value="Number(row.id)">
            {{ row['线索编号'] }}｜{{ row['发现地点'] }}｜{{ row.status }}
          </option>
        </select>
      </label>
      <button class="btn" data-testid="load-review" type="submit">回查取证进度</button>
    </form>

    <template v-if="review">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">材料是否齐备</span>
          <strong class="stat-value" :data-testid="`materials-${review.clue_id}`">
            {{ review.materials_complete ? '已齐备' : `仍缺 ${review.missing_photo_ids.length} 张` }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已接收回执</span>
          <strong class="stat-value">{{ review.receipts.length }} 份</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">当前唯一负责方</span>
          <strong class="stat-value" data-testid="responsible-party">
            {{ review.responsible_party ? review.responsible_party.party : '暂无' }}
          </strong>
        </article>
      </div>

      <div class="forensics-grid">
        <!-- 位置说明 -->
        <article class="panel">
          <h3>① 位置说明（可先于照片单独送达）</h3>
          <p v-if="review.location_note" class="panel-note">
            已接收：{{ review.location_note }}
            <small>回执 {{ review.location_receipt_no }}</small>
          </p>
          <p v-else class="panel-note muted">尚未接收位置说明，现场请求暂不可办理。</p>
          <form class="inline-form" @submit.prevent="onLocation">
            <input v-model="locationNote" data-testid="location-input" placeholder="填写位置说明" required />
            <button class="btn primary" data-testid="submit-location" type="submit">补交位置说明</button>
          </form>
        </article>

        <!-- 照片补传 -->
        <article class="panel">
          <h3>② 照片补传（逐件回执，重复提交只记一次）</h3>
          <form class="inline-form" @submit.prevent="onManifest">
            <input v-model="manifestText" data-testid="manifest-input" placeholder="应补照片标识，逗号分隔，如 p1,p2,p3" />
            <button class="btn" data-testid="submit-manifest" type="submit">登记/合并照片清单</button>
          </form>
          <form class="inline-form" @submit.prevent="onPhoto">
            <input v-model="photoId" data-testid="photo-input" placeholder="照片标识，如 p2" required />
            <button class="btn primary" data-testid="submit-photo" type="submit">补传一张照片</button>
          </form>
          <ul class="photo-list">
            <li v-for="pid in review.required_photo_ids" :key="pid" :data-testid="`photo-row-${pid}`">
              <span>{{ pid }}</span>
              <span v-if="review.received_photo_ids.includes(pid)" class="tag ok">
                已接收（{{ review.receipts.find((r: any) => r.photo_id === pid)?.receipt_no }}）
              </span>
              <span v-else class="tag missing">仍缺失</span>
            </li>
            <li v-if="!review.required_photo_ids.length" class="muted">尚未声明应补照片清单。</li>
          </ul>
        </article>

        <!-- 临时处置受理联 -->
        <article class="panel">
          <h3>③ 缺图临时处置（突发事件值班组）</h3>
          <form class="inline-form" @submit.prevent="onTempAcceptance">
            <input v-model.number="incidentId" data-testid="incident-input" type="number" placeholder="突发事件 ID" required />
            <input v-model="tempVehicle" placeholder="待命车辆（可选）" />
            <button class="btn" data-testid="submit-temp" type="submit">建立临时处置受理联</button>
          </form>
          <form class="inline-form" @submit.prevent="onStandby">
            <input v-model="standbyStage" data-testid="stage-input" placeholder="响应阶段：待命/出车/到场" required />
            <button class="btn" data-testid="submit-response" type="submit">记录现场响应</button>
          </form>
          <p v-if="review.active_temp_acceptance" class="panel-note">
            有效受理联：{{ review.active_temp_acceptance.commitment_no }}
            （{{ review.active_temp_acceptance.party }}，车辆 {{ review.active_temp_acceptance.vehicle || '未登记' }}）
          </p>
        </article>

        <!-- 正式接防 -->
        <article class="panel">
          <h3>④ 正式移交接防（正式接收组）</h3>
          <form class="inline-form" @submit.prevent="onHandover">
            <input v-model="formalVehicle" placeholder="到场车辆（可选）" />
            <input v-model="formalHandler" placeholder="接防负责人（可选）" />
            <button class="btn primary" data-testid="submit-handover" type="submit">办理正式移交接防</button>
          </form>
          <p class="panel-note muted">
            材料尚缺时后端会拒绝正式移交；接防后临时受理联让位，历史与结果仍可查。
          </p>
        </article>
      </div>

      <!-- 回执、负责方与回查 -->
      <article class="panel">
        <h3>逐件接收回执与唯一负责方回查</h3>
        <table class="data-table">
          <thead>
            <tr><th>回执号</th><th>类型</th><th>照片</th><th>接收方</th><th>接收时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="receipt in review.receipts" :key="receipt.receipt_no" :data-testid="`receipt-${receipt.receipt_no}`">
              <td>{{ receipt.receipt_no }}</td>
              <td>{{ receipt.kind }}</td>
              <td>{{ receipt.photo_id ?? '—' }}</td>
              <td>{{ receipt.team }}</td>
              <td>{{ receipt.received_at }}</td>
            </tr>
            <tr v-if="!review.receipts.length"><td colspan="5" class="empty-state">暂无接收回执</td></tr>
          </tbody>
        </table>

        <h4>处置承诺（同一现场同时只允许一份有效）</h4>
        <ul class="commit-list">
          <li v-for="item in review.temp_history" :key="item.commitment_no" :data-testid="`temp-${item.commitment_no}`">
            <span class="tag" :class="item.status === '有效' ? 'ok' : 'retired'">{{ item.kind }}｜{{ item.status }}</span>
            {{ item.commitment_no }}｜{{ item.party }}
            <small v-if="item.result">｜结果：{{ item.result }}（{{ item.closed_at }}）</small>
          </li>
          <li v-for="item in review.formal_history" :key="item.commitment_no" :data-testid="`formal-${item.commitment_no}`">
            <span class="tag" :class="item.status === '有效' ? 'ok' : 'retired'">{{ item.kind }}｜{{ item.status }}</span>
            {{ item.commitment_no }}｜{{ item.party }}
            <small>｜关联回执 {{ item.related_receipts?.length ?? 0 }} 份</small>
          </li>
          <li v-if="!review.temp_history.length && !review.formal_history.length" class="muted">暂无处置承诺。</li>
        </ul>

        <h4>突发事件实际响应</h4>
        <ul class="commit-list">
          <li v-for="(record, idx) in review.incident_responses" :key="idx" :data-testid="`response-${idx}`">
            突发事件 {{ record.incident_id ?? '—' }}｜{{ record.stage }}｜{{ record.team }}
            <small v-if="record.vehicle">｜车辆 {{ record.vehicle }}</small>
            <small>｜{{ record.at }}</small>
          </li>
          <li v-if="!review.incident_responses.length" class="muted">暂无现场响应记录。</li>
        </ul>
      </article>
    </template>

    <footer class="page-foot">
      <span v-if="message" :class="messageOk ? '' : 'error-text'" data-testid="forensics-message">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  createTempAcceptance,
  declarePhotoManifest,
  formalHandover,
  listEntries,
  loadForensicsReview,
  recordIncidentResponse,
  submitLocationNote,
  uploadCluePhoto,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const route = useRoute()
const clues = ref<EntryRow[]>([])
const clueId = ref<number>(Number(route.query.clue) || 0)
const review = ref<any>(null)
const message = ref('')
const messageOk = ref(true)

const locationNote = ref('')
const manifestText = ref('')
const photoId = ref('')
const incidentId = ref<number>(1)
const tempVehicle = ref('')
const standbyStage = ref('待命')
const formalVehicle = ref('')
const formalHandler = ref('')

function notify(ok: boolean, text: string) {
  messageOk.value = ok
  message.value = text
}

async function loadClues() {
  const payload = await listEntries('illegal_clue', { size: '200' } as unknown as Record<string, string>)
  clues.value = payload.items
  if (!clueId.value && clues.value.length) clueId.value = Number(clues.value[0].id)
  if (clueId.value) await loadReview()
}

async function loadReview() {
  if (!clueId.value) return
  const payload = await loadForensicsReview(clueId.value)
  if (!payload.ok) {
    review.value = null
    notify(false, payload.message)
    return
  }
  review.value = payload
  notify(true, '取证进度已回查')
}

async function runOp(op: () => Promise<{ ok: boolean; message: string }>) {
  try {
    const result = await op()
    notify(result.ok, result.message)
    if (result.ok) await loadReview()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '操作失败')
  }
}

function onLocation() {
  return runOp(() => submitLocationNote(clueId.value, locationNote.value))
}

function onManifest() {
  const ids = manifestText.value.split(/[，,]/).map((s) => s.trim()).filter(Boolean)
  return runOp(() => declarePhotoManifest(clueId.value, ids))
}

function onPhoto() {
  return runOp(() => uploadCluePhoto(clueId.value, photoId.value))
}

function onTempAcceptance() {
  return runOp(() =>
    createTempAcceptance(clueId.value, {
      incident_id: incidentId.value,
      vehicle: tempVehicle.value || undefined,
    }),
  )
}

function onStandby() {
  return runOp(() =>
    recordIncidentResponse(clueId.value, {
      incident_id: incidentId.value,
      stage: standbyStage.value,
      vehicle: tempVehicle.value || undefined,
    }),
  )
}

function onHandover() {
  return runOp(() =>
    formalHandover(clueId.value, {
      vehicle: formalVehicle.value || undefined,
      handler: formalHandler.value || undefined,
    }),
  )
}

onMounted(loadClues)
</script>

<style scoped>
.forensics-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  margin-bottom: 12px;
}
.panel h3,
.panel h4 {
  margin: 0 0 10px;
  font-size: 14px;
}
.panel-note {
  font-size: 13px;
  margin: 0 0 8px;
}
.panel-note small {
  color: var(--muted);
  margin-left: 6px;
}
.muted {
  color: var(--muted);
}
.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.inline-form input {
  flex: 1 1 160px;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 7px 9px;
}
.photo-list,
.commit-list {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
  font-size: 13px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.tag {
  display: inline-block;
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 12px;
  margin-right: 6px;
}
.tag.ok {
  background: #dcfae6;
  color: #067647;
}
.tag.missing {
  background: #fef3c7;
  color: #b45309;
}
.tag.retired {
  background: #e2e8f0;
  color: #475569;
}
</style>
