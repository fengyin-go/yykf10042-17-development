<template>
  <!-- 故障上报工作台：用故障维修档案包受理 C18 归档与正式调阅的入口 -->
  <section v-if="mode === 'fault'" class="archive-dock fault-dock" data-testid="fault-archive-dock">
    <div class="dock-head">
      <div>
        <strong>故障维修档案包 · 联合归档</strong>
        <span class="dock-sub">按故障编号关联确认故障与维修记录，柜台签收写柜号、归档后可正式调阅</span>
      </div>
      <RouterLink class="btn primary" :to="{ path: '/archive', query: { fault: 'F18' } }" data-testid="fault-archive-entry">
        进入 C18 档案包受理 / 调阅
      </RouterLink>
    </div>
    <div v-if="state" class="dock-body">
      <div v-for="pkg in f18Packages" :key="pkg.id" class="dock-line" :data-testid="`fault-pkg-${pkg.包号}`">
        <span class="dock-code">{{ pkg.包号 }}</span>
        <span class="badge" :class="badgeClass(pkg.状态)">{{ pkg.版本 }} · {{ pkg.状态 }}</span>
        <span>柜号 <strong>{{ pkg.柜号 || '待签收' }}</strong></span>
        <span class="muted">证据效力：有效 {{ pkg.有效证据数 }} / 失效 {{ pkg.无效证据数 }}</span>
        <RouterLink class="link" :to="{ path: '/archive', query: { fault: 'F18' } }">办理</RouterLink>
      </div>
      <p v-if="!f18Packages.length" class="muted">F18 暂无档案包，可在联合归档页组建。</p>
      <p class="dock-note">提示：F19 与 F18 故障现象描述相同，但按故障编号隔离，F19 不能取得 F18/C18 的任何材料。</p>
    </div>
    <p v-else-if="loadError" class="dock-error">{{ loadError }}</p>
  </section>

  <!-- 维修记录工作台：接收联合归档按办结结果下发的 M17 补件/更正待办 -->
  <section v-else class="archive-dock maint-dock" data-testid="maint-todo-panel">
    <div class="dock-head">
      <div>
        <strong>维修工作台 · 档案补件 / 更正待办</strong>
        <span class="dock-sub">联合归档发现证据撤回或缺件时，按办结结果向本工作台下发待办；办结生成补正维修记录</span>
      </div>
      <button class="btn" type="button" :disabled="loading" data-testid="maint-todo-refresh" @click="loadTodos">刷新待办</button>
    </div>
    <p v-if="loadError" class="dock-error" role="alert">{{ loadError }}</p>
    <table v-if="todos.length" class="data-table compact dock-table" data-testid="maint-todo-table">
      <thead><tr><th>待办号</th><th>对象</th><th>类型</th><th>关联故障/柜号</th><th>原因</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>
        <tr v-for="todo in todos" :key="todo.id" :data-testid="`maint-todo-row-${todo.id}`" :data-status="todo.状态">
          <td>{{ todo.待办编号 }}</td>
          <td><strong>{{ todo.对象编号 }}</strong></td>
          <td>{{ todo.类型 }}</td>
          <td>{{ todo.关联故障编号 }}<span v-if="todo.柜号"> / {{ todo.柜号 }}</span></td>
          <td class="wrap">{{ todo.原因 }}</td>
          <td><span class="badge" :class="todo.状态 === '已办结' ? 'ok' : 'warn'">{{ todo.状态 }}</span></td>
          <td>
            <button v-if="todo.状态 === '待办'" class="link" type="button"
              :data-testid="`maint-complete-${todo.id}`" @click="openComplete(todo)">
              办理补件/更正
            </button>
            <span v-else class="muted">{{ todo.补正记录编号 || '已办结' }}</span>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else-if="!loading" class="muted">暂无档案补件待办。</p>

    <div v-if="target" class="modal-backdrop" data-testid="maint-complete-modal" @click.self="target = null">
      <form class="modal" @submit.prevent="submitComplete">
        <h3>办理 {{ target.对象编号 }} 补件/更正 · {{ target.待办编号 }}</h3>
        <label class="create-field"><span>补正记录编号</span>
          <input v-model="form.code" data-testid="maint-correction-code" />
        </label>
        <label class="create-field"><span>维修内容（更正）</span>
          <textarea v-model="form.维修内容" rows="3" data-testid="maint-correction-content"></textarea>
        </label>
        <label class="create-field"><span>更换部件</span>
          <input v-model="form.更换部件" data-testid="maint-correction-part" />
        </label>
        <label class="create-field"><span>维修人员</span>
          <input v-model="form.维修人员" data-testid="maint-correction-worker" />
        </label>
        <p v-if="actionError" class="error-text">{{ actionError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="target = null">取消</button>
          <button class="btn primary" data-testid="maint-complete-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '提交补正并办结' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { completeTodo, getArchiveState, type ArchiveState, type WorkTodo } from '@/api/archive'

const props = defineProps<{ mode: 'fault' | 'maintenance' }>()

const state = ref<ArchiveState | null>(null)
const todos = ref<WorkTodo[]>([])
const loading = ref(false)
const loadError = ref('')
const target = ref<WorkTodo | null>(null)
const submitting = ref(false)
const actionError = ref('')
const form = ref({
  code: 'M17-R1',
  维修内容: 'M17 撤回后补正：重新更换闪光控制板并经批次复检合格，复测闪光频率正常，提交更正完工记录',
  更换部件: '闪光控制板 CTRL-220（复检合格批次 B220-2612）',
  维修人员: '维修员 李辙',
  更正说明: '原批次复检不合格已撤回；更换合格批次并复测通过。',
})

const f18Packages = computed(() =>
  (state.value?.packages ?? []).filter((p) => p.故障编号 === 'F18'),
)

function badgeClass(status: string): string {
  if (status.includes('已正式归档')) return 'ok'
  if (status.includes('部分归档')) return 'warn'
  if (status === '已签收待归档') return 'info'
  return 'muted-badge'
}

async function loadFaultState() {
  loading.value = true
  loadError.value = ''
  try {
    state.value = await getArchiveState()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '归档状态读取失败'
  } finally {
    loading.value = false
  }
}

async function loadTodos() {
  loading.value = true
  loadError.value = ''
  try {
    const snapshot = await getArchiveState()
    state.value = snapshot
    todos.value = snapshot.todos.filter((t) => t.工作台 === '维修工作台')
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '待办读取失败'
  } finally {
    loading.value = false
  }
}

function openComplete(todo: WorkTodo) {
  target.value = todo
  actionError.value = ''
  form.value = {
    code: `${todo.对象编号}-R1`,
    维修内容: `${todo.对象编号} 撤回后补正：重新更换相关部件并经复检合格，复测正常，提交更正完工记录`,
    更换部件: '闪光控制板 CTRL-220（复检合格批次 B220-2612）',
    维修人员: '维修员 李辙',
    更正说明: '原批次复检不合格已撤回；更换合格批次并复测通过。',
  }
}

async function submitComplete() {
  if (!target.value) return
  submitting.value = true
  actionError.value = ''
  try {
    await completeTodo(target.value.id, { ...form.value })
    target.value = null
    await loadTodos()
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '补正提交失败'
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  if (props.mode === 'fault') void loadFaultState()
  else void loadTodos()
})
</script>

<style scoped>
.archive-dock { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin: 0 0 14px; }
.dock-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.dock-head strong { font-size: 15px; color: #193e30; display: block; }
.dock-sub { color: var(--muted); font-size: 12.5px; }
.dock-body { margin-top: 10px; display: flex; flex-direction: column; gap: 8px; }
.dock-line { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 13px; background: #f7faf7; border: 1px solid #e2ebe4; border-radius: 8px; padding: 8px 12px; }
.dock-code { font-family: "IBM Plex Mono", monospace; font-weight: 700; color: #173c32; }
.dock-note { margin: 6px 0 0; font-size: 12px; color: #9a5b06; }
.dock-error { color: #b42318; font-size: 13px; }
.dock-table { margin-top: 10px; }
.wrap { white-space: normal; min-width: 180px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; background: #eef2f0; color: #445; }
.badge.ok { background: #e7f6ec; color: #176b3a; }
.badge.warn { background: #fdf3e2; color: #9a5b06; }
.badge.info { background: #e8f0fe; color: #1f4fb0; }
.badge.muted-badge { background: #eef2f0; color: #50665e; }
</style>
