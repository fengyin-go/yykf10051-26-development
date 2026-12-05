/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  correction?: { actions: string[]; note: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type CorrectionCandidate = {
  key: string
  name: string
  source: string
  scope: string
  min_axle: number
  max_axle: number
  instrument: string | null
  applicable: boolean
  result: number | null
  reason: string
}

export type CorrectionDetail = {
  id: number
  弯沉编号: string
  原始读数: string | number
  加载轴重: string | number
  仪器: string
  项目门槛: number
  候选: CorrectionCandidate[]
  已采用:
    | {
        采用校正表: string
        校正值: number
        处置建议: string
        原始读数: string | number
        原始轴重: string | number
      }
    | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
