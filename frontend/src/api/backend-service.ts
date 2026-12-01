import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// --- 跨模块联动 API ---

export async function loadCrossDashboard(): Promise<any> {
  const response = await request('/api/cross/dashboard')
  if (!response.ok) throw new Error('跨模块看板读取失败')
  return await response.json()
}

export async function loadRouteObservations(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/observations`)
  if (!response.ok) throw new Error('路线关联观测加载失败')
  return await response.json()
}

export async function loadRouteIllegalClues(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/illegal-clues`)
  if (!response.ok) throw new Error('路线关联线索加载失败')
  return await response.json()
}

export async function loadReportSummary(reportId: number): Promise<any> {
  const response = await request(`/api/cross/report/${reportId}/summary`)
  if (!response.ok) throw new Error('报告汇总加载失败')
  return await response.json()
}

// --- 弱网补充取证 API：所有补交都挂在原线索上，重试不另开线索 ---

async function postForensics(path: string, body: Record<string, unknown> = {}): Promise<ActionResult> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return await response.json()
}

export async function loadForensicsReview(clueId: number): Promise<any> {
  const response = await request(`/api/forensics/clues/${clueId}`)
  if (!response.ok) throw new Error('取证进度回查失败')
  return await response.json()
}

export async function declarePhotoManifest(clueId: number, photoIds: string[]): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/manifest`, { photo_ids: photoIds })
}

export async function submitLocationNote(
  clueId: number,
  note: string,
  team?: string,
): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/location`, { note, team })
}

export async function uploadCluePhoto(
  clueId: number,
  photoId: string,
  team?: string,
): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/photos`, { photo_id: photoId, team })
}

export async function createTempAcceptance(
  clueId: number,
  payload: { incident_id: number; team?: string; vehicle?: string; basis?: string },
): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/temp-acceptance`, payload)
}

export async function recordIncidentResponse(
  clueId: number,
  payload: { incident_id: number; stage: string; team?: string; vehicle?: string; note?: string },
): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/incident-response`, payload)
}

export async function formalHandover(
  clueId: number,
  payload: { team?: string; vehicle?: string; handler?: string } = {},
): Promise<ActionResult> {
  return postForensics(`/api/forensics/clues/${clueId}/formal-handover`, payload)
}
