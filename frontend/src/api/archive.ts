/** 联合归档（故障维修档案包）接口封装：全部走统一 request，下载产物保留文件名。 */
import { request } from './client'

export type Json = Record<string, any>

export interface ArchiveState {
  ok: boolean
  scenario: string
  cabinet_default: string
  packages: ArchivePackage[]
  receipts: Receipt[]
  files: ArchiveFile[]
  todos: WorkTodo[]
  retrievals: Json[]
  events: ArchiveEvent[]
  faults: Json[]
  maintenance: Json[]
}

export interface PackageMember {
  证据编号: string
  证据名称: string
  来源模块: string
  记录id: number
  业务编号?: string
  打包时状态: string
  快照: Json
  快照哈希: string
  当前状态?: string
  当前有效?: boolean
  效力说明?: string
}

export interface ArchivePackage {
  id: number
  包号: string
  包类型: string
  故障编号: string
  故障记录id: number
  版本: string
  版本号: number
  状态: string
  柜号: string | null
  打包人: string
  打包时间: string
  提交时间: string | null
  签收时间: string | null
  签收单号: string | null
  说明: string
  成员: PackageMember[]
  内容哈希: string
  不可变: boolean
  有效证据数?: number
  无效证据数?: number
  归档档案号?: string
  归档时间?: string
}

export interface ReceiptItem {
  证据编号: string
  材料名称: string
  数量: number
}

export interface Receipt {
  id: number
  签收单号: string
  柜号: string
  故障编号: string
  包号: string
  包版本: string
  签收人: string
  交单人: string
  签收时间: string
  签收地点: string
  收到材料: ReceiptItem[]
  签收备注: string
  签收单已交付查档人: boolean
  交付时间: string | null
  查档人: string | null
  状态: string
  哈希: string
}

export interface FiledMember {
  证据编号: string
  证据名称: string
  来源模块: string
  记录id: number
  业务编号?: string
  打包版本: string
  来源包号: string
  归档时状态: string
  归档快照: Json
  快照哈希: string
  补正自?: string
}

export interface SupplementItem {
  证据编号: string
  证据名称: string
  打包时状态: string
  当前状态: string
  原因: string
  处置: string
}

export interface CompareRow {
  原签收项: string
  签收时版本: string
  实际归档: string
  结论: string
}

export interface CompareResult {
  ok: boolean
  receipt: Receipt | null
  file: ArchiveFile | null
  comparison: { rows: CompareRow[]; 结论: string }
}

export interface ArchiveFile {
  id: number
  档案号: string
  柜号: string
  故障编号: string
  来源包号: string
  来源包版本: string
  关联签收单号: string | null
  成员: FiledMember[]
  补件清单: SupplementItem[]
  比对: { rows: CompareRow[]; 结论: string }
  状态: string
  归档时间: string
  归档人: string
  归档结论: string
  内容哈希: string
}

export interface WorkTodo {
  id: number
  待办编号: string
  工作台: string
  类型: string
  对象编号: string
  关联故障编号: string
  柜号: string | null
  标题: string
  原因: string
  来源: string
  状态: '待办' | '已办结' | string
  下发时间: string
  下发人: string
  办结时间: string | null
  办结结果: string | null
  补正记录编号?: string
  补正记录id?: number
}

export interface ArchiveEvent {
  id: number
  时间: string
  类型: string
  故障编号?: string
  包号?: string
  柜号?: string | null
  签收单号?: string
  档案号?: string
  操作人?: string
  内容: string
}

export interface RetrieveResult {
  ok: boolean
  调阅性质: string
  mode: 'trial' | 'formal'
  admitted: boolean
  cabinet: string | null
  fault: string | null
  evidence: string
  package?: { 包号: string; 版本: string; 状态: string; 柜号: string | null }
  receipt?: Receipt | null
  package_assessment?: Json[]
  materials: Json[]
  blocked: Json[]
  warnings: string[]
  message: string
  archive_file?: { id: number; 档案号: string; 归档时间: string; 归档人: string; 归档结论: string }
  comparison?: CompareResult['comparison']
}

async function jsonOrThrow<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const text = await response.text()
  const data = text ? JSON.parse(text) : {}
  if (!response.ok) {
    throw new Error((data && (data.detail || data.message)) || `接口返回 ${response.status}`)
  }
  return data as T
}

export function getArchiveState(): Promise<ArchiveState> {
  return jsonOrThrow<ArchiveState>('/api/archive/state')
}

export function resetScenario(): Promise<ArchiveState> {
  return jsonOrThrow<ArchiveState>('/api/archive/scenario/reset', { method: 'POST', body: '{}' })
}

export function retrieveArchive(params: {
  cabinet?: string
  fault?: string
  evidence?: string
  mode?: 'trial' | 'formal'
  operator?: string
}): Promise<RetrieveResult> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') query.set(key, String(value))
  }
  return jsonOrThrow<RetrieveResult>(`/api/archive/retrieve?${query.toString()}`)
}

export function faultDossier(faultCode: string): Promise<Json> {
  return jsonOrThrow<Json>(`/api/archive/faults/${encodeURIComponent(faultCode)}/dossier`)
}

export function cabinetView(cabinet: string): Promise<Json> {
  return jsonOrThrow<Json>(`/api/archive/cabinets/${encodeURIComponent(cabinet)}`)
}

export function createPackage(body: {
  fault: string
  member_codes?: string[]
  label?: string
  note?: string
  operator?: string
}): Promise<{ ok: boolean; message: string; package: ArchivePackage }> {
  return jsonOrThrow(`/api/archive/packages`, { method: 'POST', body: JSON.stringify(body) })
}

export function submitPackage(packageNo: string): Promise<{ ok: boolean; message: string; package: ArchivePackage }> {
  return jsonOrThrow(`/api/archive/packages/${encodeURIComponent(packageNo)}/submit`, {
    method: 'POST',
    body: '{}',
  })
}

export function signPackage(
  packageNo: string,
  body: { cabinet: string; signer?: string; note?: string },
): Promise<{ ok: boolean; message: string; receipt: Receipt; package: ArchivePackage; warnings: string[] }> {
  return jsonOrThrow(`/api/archive/packages/${encodeURIComponent(packageNo)}/sign`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function archivePackage(
  packageNo: string,
  body: { scope: 'all' | 'valid-only'; archiver?: string },
): Promise<{ ok: boolean; message: string; file: ArchiveFile; package: ArchivePackage; comparison: CompareResult['comparison'] }> {
  return jsonOrThrow(`/api/archive/packages/${encodeURIComponent(packageNo)}/archive`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function dispatchRemedy(
  faultCode: string,
  body: { maintenance_code?: string; kind?: string; reason?: string; cabinet?: string },
): Promise<{ ok: boolean; message: string; todo: WorkTodo }> {
  return jsonOrThrow(`/api/archive/faults/${encodeURIComponent(faultCode)}/remedy`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function completeTodo(
  todoRef: number | string,
  correction: Record<string, string>,
): Promise<{ ok: boolean; message: string; todo: WorkTodo; maintenance: Json }> {
  return jsonOrThrow(`/api/archive/todos/${encodeURIComponent(String(todoRef))}/complete`, {
    method: 'POST',
    body: JSON.stringify({ correction }),
  })
}

export function compareArchive(params: {
  receipt_no?: string
  file_ref?: number | string
  cabinet?: string
  fault?: string
}): Promise<CompareResult> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') query.set(key, String(value))
  }
  return jsonOrThrow<CompareResult>(`/api/archive/compare?${query.toString()}`)
}

/** 下载档案产物（ZIP/JSON/MD），优先使用 Content-Disposition 里的文件名。 */
export async function downloadArtifact(path: string, fallbackName: string): Promise<void> {
  const response = await request(path)
  if (!response.ok) {
    let detail = `下载失败（${response.status}）`
    try {
      const data = await response.json()
      detail = data.detail || data.message || detail
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(detail)
  }
  const blob = await response.blob()
  const disposition = response.headers.get('Content-Disposition') || ''
  let filename = fallbackName
  const star = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  if (star) {
    filename = decodeURIComponent(star[1])
  } else if (plain) {
    filename = plain[1]
  }
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export const packageDownloadUrl = (packageNo: string, fmt: 'zip' | 'json' | 'md' = 'zip') =>
  `/api/archive/packages/${encodeURIComponent(packageNo)}/download?fmt=${fmt}`

export const fileDownloadUrl = (fileRef: number | string, fmt: 'zip' | 'json' | 'md' = 'zip') =>
  `/api/archive/files/${encodeURIComponent(String(fileRef))}/download?fmt=${fmt}`

export const receiptDownloadUrl = (receiptNo: string, fmt: 'md' | 'json' = 'md') =>
  `/api/archive/receipts/${encodeURIComponent(receiptNo)}/download?fmt=${fmt}`
