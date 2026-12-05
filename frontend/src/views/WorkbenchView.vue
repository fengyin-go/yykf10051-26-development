<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <p v-if="meta.correction" class="correction-note" data-testid="correction-note">
      {{ meta.correction.note }}
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="startAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showCorrection" class="modal-backdrop" data-testid="correction-modal">
      <section class="modal correction-modal">
        <h3>轴重校正核对 · {{ correction?.弯沉编号 }}</h3>
        <dl class="dag-detail correction-raw">
          <div>
            <dt>原始读数</dt>
            <dd data-testid="correction-raw">{{ correction?.原始读数 ?? '—' }}</dd>
          </div>
          <div>
            <dt>加载轴重</dt>
            <dd data-testid="correction-axle">{{ correction?.加载轴重 ?? '—' }}</dd>
          </div>
          <div>
            <dt>仪器</dt>
            <dd>{{ correction?.仪器 ?? '—' }}</dd>
          </div>
          <div>
            <dt>项目门槛</dt>
            <dd data-testid="correction-threshold">{{ correction?.项目门槛 ?? '—' }}</dd>
          </div>
        </dl>
        <table class="data-table correction-table">
          <thead>
            <tr>
              <th>校正表</th>
              <th>适用区间</th>
              <th>是否适用</th>
              <th>校正值</th>
              <th>本次采用</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in correction?.候选 ?? []"
              :key="item.key"
              :data-testid="`candidate-${item.key}`"
              :data-applicable="item.applicable ? 'true' : 'false'"
            >
              <td>{{ item.name }}<small class="muted">（{{ item.source }}）</small></td>
              <td>{{ item.min_axle }}～{{ item.max_axle }}</td>
              <td>{{ item.applicable ? '是' : `否：${item.reason}` }}</td>
              <td :data-testid="`candidate-value-${item.key}`">{{ item.result ?? '—' }}</td>
              <td>
                <input
                  v-model="selectedTable"
                  type="radio"
                  :value="item.name"
                  :disabled="!item.applicable"
                  :data-testid="`candidate-pick-${item.key}`"
                />
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="correction?.已采用" class="correction-adopted" data-testid="correction-adopted">
          已采用：{{ correction.已采用.采用校正表 }}，校正值 {{ correction.已采用.校正值 }}，
          原始轴重 {{ correction.已采用.原始轴重 }}。
        </p>
        <p v-if="errorMessage" class="error-text" data-testid="correction-error">{{ errorMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCorrection = false">取消</button>
          <button class="btn primary" data-testid="submit-correction" type="button" :disabled="acting" @click="submitCorrection">
            {{ acting ? '提交中…' : `确认${pendingAction}` }}
          </button>
        </div>
      </section>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadCorrection,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { CorrectionDetail, EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow, values: Record<string, string> = {}) {
  errorMessage.value = ''
  acting.value = true
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    showCorrection.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
    throw error
  } finally {
    acting.value = false
  }
}

const showCorrection = ref(false)
const acting = ref(false)
const correction = ref<CorrectionDetail | null>(null)
const selectedTable = ref('')
const pendingAction = ref('')
const pendingRow = ref<EntryRow | null>(null)

async function startAction(action: string, row: EntryRow) {
  if (!meta.correction || !meta.correction.actions.includes(action)) {
    void runAction(action, row)
    return
  }
  errorMessage.value = ''
  pendingAction.value = action
  pendingRow.value = row
  selectedTable.value = ''
  try {
    correction.value = await loadCorrection(meta.key, Number(row.id))
    showCorrection.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '轴重校正核对读取失败'
  }
}

async function submitCorrection() {
  if (!pendingRow.value) return
  const payload: Record<string, string> = {}
  if (selectedTable.value) payload['采用校正表'] = selectedTable.value
  try {
    await runAction(pendingAction.value, pendingRow.value, payload)
  } catch {
    // 失败原因已显示在页脚
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
