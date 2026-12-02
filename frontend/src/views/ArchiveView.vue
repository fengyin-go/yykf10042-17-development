<template>
  <section class="page archive-page" data-testid="archive-page" :data-scenario="state?.scenario ?? ''">
    <header class="page-head">
      <div>
        <h2>联合归档 · 故障维修档案包</h2>
        <p class="page-desc">
          档案员把「确认故障 + 对应维修记录」打包为故障维修档案包，凭包交柜台签收（写入柜号）并提交正式归档；
          查档人可按柜号试办调阅，补证以新包办理，原包内容与原签收始终冻结可查。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="archive-refresh" type="button" :disabled="loading" @click="reload">
          {{ loading ? '刷新中…' : '刷新台账' }}
        </button>
        <button class="btn ghost" data-testid="scenario-reset" type="button" @click="resetScenarioToOpening">
          重置 S11 开场
        </button>
        <button class="btn primary" data-testid="open-create-package" type="button" @click="openCreate">
          组建新档案包
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="alert error" role="alert" data-testid="archive-error">{{ errorMessage }}</p>
    <p v-if="successMessage" class="alert success" role="status" data-testid="archive-success">{{ successMessage }}</p>

    <!-- 办理进度指引 -->
    <ol class="step-bar" data-testid="step-bar">
      <li v-for="step in steps" :key="step.key" class="step" :class="{ done: step.done, active: step.active }" :data-testid="`step-${step.key}`">
        <span class="step-no">{{ step.done ? '✓' : step.no }}</span>
        <span class="step-label">{{ step.label }}</span>
      </li>
    </ol>

    <div class="arch-grid two-col">
      <!-- 按柜号试办调阅 -->
      <article class="arch-card" data-testid="retrieve-card">
        <h3>① 按柜号试办调阅</h3>
        <p class="card-hint">查档人持旧签收单上的柜号（如 C18）先试调 M16；系统按记录当前效力判定，撤回的 M17 不会被当作已归档证据。</p>
        <form class="inline-form" @submit.prevent="doTrial">
          <label>柜号
            <input v-model="trialForm.cabinet" data-testid="trial-cabinet" placeholder="C18" />
          </label>
          <label>证据编号
            <input v-model="trialForm.evidence" data-testid="trial-evidence" placeholder="M16" />
          </label>
          <div class="inline-actions">
            <button class="btn primary" data-testid="trial-btn" type="submit" :disabled="busy">试办调阅</button>
            <button class="btn" data-testid="formal-btn" type="button" :disabled="busy" @click="doFormal">正式调阅</button>
          </div>
        </form>
        <div v-if="retrieveResult" class="retrieve-result" data-testid="retrieve-result" :data-admitted="String(retrieveResult.admitted)">
          <div class="verdict" :class="retrieveResult.admitted ? 'ok' : 'bad'" data-testid="retrieve-verdict">
            {{ retrieveResult.调阅性质 }}：{{ retrieveResult.admitted ? '准予提供' : '不予提供' }}
          </div>
          <p class="result-message">{{ retrieveResult.message }}</p>
          <p v-if="retrieveResult.receipt" class="receipt-line">
            原签收：<strong>{{ retrieveResult.receipt.签收单号 }}</strong> ｜ 柜号
            <strong>{{ retrieveResult.receipt.柜号 }}</strong> ｜ {{ retrieveResult.receipt.签收人 }} ｜
            {{ retrieveResult.receipt.签收时间 }}
          </p>
          <div v-for="m in retrieveResult.materials" :key="m['证据编号']" class="evidence-box ok" :data-testid="`retrieve-material-${m['证据编号']}`">
            <div class="evidence-head">
              <strong>{{ m['证据编号'] }}</strong>
              <span class="badge ok">{{ m['当前状态'] }} · 有效</span>
              <span v-if="m['补正自']" class="badge warn">补正自 {{ m['补正自'] }}</span>
              <span class="muted">{{ m['证据名称'] }}</span>
            </div>
            <dl class="kv">
              <template v-for="(value, key) in materialFields(m['材料记录'] || m)" :key="String(key)">
                <dt>{{ key }}</dt><dd>{{ value }}</dd>
              </template>
            </dl>
          </div>
          <div v-for="b in retrieveResult.blocked" :key="b['证据编号']" class="evidence-box bad" :data-testid="`retrieve-blocked-${b['证据编号']}`">
            <div class="evidence-head">
              <strong>{{ b['证据编号'] }}</strong>
              <span class="badge bad">阻止</span>
            </div>
            <p class="block-reason">{{ b['效力说明'] }}</p>
            <p v-if="b['补件处置']" class="muted">处置：{{ b['补件处置'] }}</p>
          </div>
          <ul v-if="retrieveResult.warnings?.length" class="warning-list" data-testid="retrieve-warnings">
            <li v-for="(w, i) in retrieveResult.warnings" :key="i">{{ w }}</li>
          </ul>
        </div>
      </article>

      <!-- 故障编号隔离核验 -->
      <article class="arch-card" data-testid="isolation-card">
        <h3>② 故障编号隔离核验</h3>
        <p class="card-hint">F19 与 F18 故障现象描述相同，但归档材料只按故障编号关联；用 F19 或「C18+F19」都不得取得 F18 材料。</p>
        <form class="inline-form" @submit.prevent="doIsolation">
          <label>故障编号
            <input v-model="isolationFault" data-testid="isolation-fault" placeholder="F19" />
          </label>
          <div class="inline-actions">
            <button class="btn primary" data-testid="isolation-btn" type="submit" :disabled="busy">查询该故障卷宗</button>
          </div>
        </form>
        <div v-if="isolationResult" class="isolation-result" data-testid="isolation-result" :data-ok="String(isolationResult.ok)">
          <div class="verdict" :class="isolationResult.ok ? 'ok' : 'bad'">
            {{ isolationResult.ok ? '查到归档卷宗' : '已隔离 / 无材料' }}
          </div>
          <p>{{ isolationResult.message }}</p>
          <ul v-if="isolationResult.dossier">
            <li>柜号：{{ isolationResult.dossier.cabinet || '—' }}</li>
            <li>档案包：{{ isolationResult.dossier.packages?.map((p: ArchivePackage) => p.包号).join('、') || '—' }}</li>
            <li>正式档案：{{ isolationResult.dossier.files?.map((f: ArchiveFile) => f.档案号).join('、') || '—' }}</li>
          </ul>
        </div>

        <h3 class="sub-title">维修工作台 · 补件/更正待办</h3>
        <p class="card-hint">归档办结后按结果向维修工作台下发 M17 的补件或更正待办；办结即生成补正维修记录。</p>
        <div class="todo-actions">
          <button class="btn" data-testid="dispatch-m17" type="button" :disabled="busy || hasOpenM17Todo" @click="dispatchM17">
            {{ hasOpenM17Todo ? 'M17 待办已下发' : '下发 M17 补件/更正待办' }}
          </button>
        </div>
        <table class="data-table compact" data-testid="todo-table">
          <thead><tr><th>待办号</th><th>对象</th><th>类型</th><th>原因</th><th>状态</th><th>办理</th></tr></thead>
          <tbody>
            <tr v-for="todo in state?.todos ?? []" :key="todo.id" :data-testid="`todo-row-${todo.id}`" :data-status="todo.状态">
              <td>{{ todo.待办编号 }}</td>
              <td>{{ todo.对象编号 }}</td>
              <td>{{ todo.类型 }}</td>
              <td class="wrap">{{ todo.原因 }}</td>
              <td><span class="badge" :class="todo.状态 === '已办结' ? 'ok' : 'warn'">{{ todo.状态 }}</span></td>
              <td>
                <button v-if="todo.状态 === '待办'" class="link" :data-testid="`todo-complete-${todo.id}`" type="button" @click="openComplete(todo)">
                  办理补件/更正
                </button>
                <span v-else class="muted">{{ todo.补正记录编号 || '已办结' }}</span>
              </td>
            </tr>
            <tr v-if="!state?.todos?.length"><td colspan="6" class="empty-state">暂无待办；归档缺件或手动下发后出现在这里</td></tr>
          </tbody>
        </table>
      </article>
    </div>

    <!-- 档案包台账 -->
    <article class="arch-card" data-testid="package-card">
      <h3>③ 故障维修档案包（含初版包与补正新包）</h3>
      <div class="table-scroll">
        <table class="data-table" data-testid="package-table">
          <thead>
            <tr>
              <th>包号</th><th>故障编号</th><th>版本</th><th>柜号</th><th>状态</th>
              <th>证据（效力）</th><th>签收单</th><th>打包时间</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pkg in state?.packages ?? []" :key="pkg.id" :data-testid="`pkg-row-${pkg.id}`" :data-package-no="pkg.包号" :data-status="pkg.状态">
              <td><strong>{{ pkg.包号 }}</strong></td>
              <td>{{ pkg.故障编号 }}</td>
              <td>{{ pkg.版本 }}</td>
              <td>{{ pkg.柜号 || '—' }}</td>
              <td><span class="badge" :class="packageBadgeClass(pkg.状态)">{{ pkg.状态 }}</span></td>
              <td>
                <span v-for="m in pkg.成员" :key="m.证据编号" class="member-chip"
                  :class="m.当前有效 ? 'ok' : 'bad'" :title="m.效力说明">
                  {{ m.证据编号 }}{{ m.当前有效 ? '✓' : '✗' }}
                </span>
                <span class="muted">有效 {{ pkg.有效证据数 }} / 失效 {{ pkg.无效证据数 }}</span>
              </td>
              <td>{{ pkg.签收单号 || '—' }}</td>
              <td class="nowrap">{{ pkg.打包时间 }}</td>
              <td class="row-actions arch-actions">
                <button class="link" :data-testid="`pkg-detail-${pkg.id}`" type="button" @click="openDetail(pkg)">详情/轨迹</button>
                <button class="link" :data-testid="`pkg-download-${pkg.包号}`" type="button" @click="downloadPkg(pkg)">下载包文件</button>
                <button v-if="pkg.状态 === '已建包'" class="link" :data-testid="`pkg-submit-${pkg.id}`" type="button" @click="submitPkg(pkg)">提交柜台</button>
                <button v-if="pkg.状态 === '已提交柜台' || pkg.状态 === '已建包'" class="link"
                  :data-testid="`pkg-sign-${pkg.id}`" type="button" @click="openSign(pkg)">柜台签收/写柜号</button>
                <template v-if="pkg.状态 === '已签收待归档'">
                  <button class="link" :data-testid="`pkg-archive-valid-${pkg.id}`" type="button" @click="archivePkg(pkg, 'valid-only')">
                    仅归档有效材料·缺件列同柜补件
                  </button>
                  <button class="link danger" :data-testid="`pkg-archive-all-${pkg.id}`" type="button" @click="archivePkg(pkg, 'all')">
                    整包归档（严格校验）
                  </button>
                </template>
                <button v-if="pkg.归档档案号" class="link" type="button" @click="focusFile(pkg.归档档案号!)">查看归入档案</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <div class="arch-grid two-col">
      <!-- 原签收单 -->
      <article class="arch-card" data-testid="receipt-card">
        <h3>④ 柜台签收单（原单不可更改）</h3>
        <div class="table-scroll">
          <table class="data-table compact" data-testid="receipt-table">
            <thead><tr><th>签收单号</th><th>柜号</th><th>故障</th><th>包号</th><th>签收人/时间</th><th>交付查档人</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="r in state?.receipts ?? []" :key="r.id" :data-testid="`receipt-row-${r.id}`">
                <td><strong>{{ r.签收单号 }}</strong></td>
                <td><span class="cabinet-tag">{{ r.柜号 }}</span></td>
                <td>{{ r.故障编号 }}</td>
                <td>{{ r.包号 }}</td>
                <td class="nowrap">{{ r.签收人 }}<br /><span class="muted">{{ r.签收时间 }}</span></td>
                <td>{{ r.签收单已交付查档人 ? `已交付 ${r.查档人 || ''}` : '未交付' }}</td>
                <td class="row-actions">
                  <button class="link" :data-testid="`receipt-view-${r.id}`" type="button" @click="viewReceipt(r)">查看</button>
                  <button class="link" :data-testid="`receipt-download-${r.id}`" type="button" @click="downloadReceipt(r)">下载</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <!-- 正式档案文件 -->
      <article class="arch-card" data-testid="file-card">
        <h3>⑤ 正式档案文件（实际归入证据）</h3>
        <div class="table-scroll">
          <table class="data-table compact" data-testid="file-table">
            <thead><tr><th>档案号</th><th>柜号</th><th>故障</th><th>来源包</th><th>归入证据</th><th>归档时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="f in state?.files ?? []" :key="f.id" :data-testid="`file-row-${f.id}`" :data-archive-no="f.档案号">
                <td><strong>{{ f.档案号 }}</strong></td>
                <td><span class="cabinet-tag">{{ f.柜号 }}</span></td>
                <td>{{ f.故障编号 }}</td>
                <td>{{ f.来源包号 }}</td>
                <td>
                  <span v-for="m in f.成员" :key="m.证据编号" class="member-chip ok">{{ m.证据编号 }}</span>
                  <span v-for="s in f.补件清单" :key="s.证据编号" class="member-chip bad" :title="s.原因">{{ s.证据编号 }}待补</span>
                </td>
                <td class="nowrap">{{ f.归档时间 }}</td>
                <td class="row-actions">
                  <button class="link" :data-testid="`file-view-${f.id}`" type="button" @click="viewFile(f)">查看版本</button>
                  <button class="link" :data-testid="`file-compare-${f.id}`" type="button" @click="openCompare(f)">比对原签收</button>
                  <button class="link" :data-testid="`file-download-${f.id}`" type="button" @click="downloadFile(f)">下载档案文件</button>
                </td>
              </tr>
              <tr v-if="!state?.files?.length"><td colspan="7" class="empty-state">尚未正式归档；完成签收与归档后这里生成正式档案文件</td></tr>
            </tbody>
          </table>
        </div>
      </article>
    </div>

    <!-- 档案包详情弹窗 -->
    <div v-if="detailPkg" class="modal-backdrop" data-testid="package-detail-modal" @click.self="detailPkg = null">
      <div class="modal wide">
        <h3>档案包详情 · {{ detailPkg.包号 }}（{{ detailPkg.版本 }}）</h3>
        <dl class="kv grid-kv">
          <dt>故障编号</dt><dd>{{ detailPkg.故障编号 }}</dd>
          <dt>柜号</dt><dd>{{ detailPkg.柜号 || '—' }}</dd>
          <dt>状态</dt><dd>{{ detailPkg.状态 }}</dd>
          <dt>内容哈希</dt><dd class="hash">{{ detailPkg.内容哈希 }}</dd>
        </dl>
        <h4>包内证据（冻结快照 + 当前效力）</h4>
        <div v-for="m in detailPkg.成员" :key="m.证据编号" class="detail-member" :data-testid="`detail-member-${m.证据编号}`">
          <div class="evidence-head">
            <strong>{{ m.证据编号 }}</strong>
            <span class="badge" :class="m.当前有效 ? 'ok' : 'bad'">{{ m.当前状态 }} / {{ m.当前有效 ? '有效' : '失效' }}</span>
            <span class="muted">{{ m.效力说明 }}</span>
          </div>
          <pre class="snapshot">{{ JSON.stringify(m.快照, null, 2) }}</pre>
        </div>
        <h4>办理轨迹</h4>
        <ul class="event-list">
          <li v-for="e in packageEvents(detailPkg)" :key="e.id">
            <span class="event-time">{{ e.时间 }}</span><span class="event-type">{{ e.类型 }}</span>{{ e.内容 }}
          </li>
        </ul>
        <div class="page-actions">
          <button class="btn" type="button" @click="downloadPkg(detailPkg)">下载该包文件</button>
          <button class="btn primary" type="button" @click="detailPkg = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 柜台签收弹窗 -->
    <div v-if="signTarget" class="modal-backdrop" data-testid="sign-modal" @click.self="signTarget = null">
      <form class="modal" @submit.prevent="submitSign">
        <h3>柜台签收 · {{ signTarget.包号 }}</h3>
        <p class="card-hint">柜台核对包内材料后签收并写入柜号；柜号与故障编号绑定，不能跨故障复用。</p>
        <label class="create-field"><span>柜号 *</span>
          <input v-model="signForm.cabinet" data-testid="sign-cabinet" required placeholder="C18" />
        </label>
        <label class="create-field"><span>签收人</span>
          <input v-model="signForm.signer" data-testid="sign-signer" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="signTarget = null">取消</button>
          <button class="btn primary" data-testid="sign-submit" type="submit" :disabled="busy">确认签收并写柜号</button>
        </div>
      </form>
    </div>

    <!-- 组建新包弹窗 -->
    <div v-if="createOpen" class="modal-backdrop" data-testid="create-package-modal" @click.self="createOpen = false">
      <form class="modal wide" @submit.prevent="submitCreate">
        <h3>组建故障维修档案包（新包）</h3>
        <label class="create-field"><span>故障编号 *</span>
          <input v-model="createForm.fault" data-testid="create-fault" required placeholder="F18" />
        </label>
        <p class="card-hint">勾选要装入本包的确认故障与维修记录；快照在组建时点冻结，后续撤回/补正不影响本包。</p>
        <div class="member-picker" data-testid="member-picker">
          <label v-for="cand in memberCandidates" :key="cand.code" class="pick-item">
            <input type="checkbox" :value="cand.code" v-model="createForm.codes"
              :data-testid="`create-member-${cand.code}`" />
            <span><strong>{{ cand.code }}</strong> <span class="muted">[{{ cand.kind }}] {{ cand.label }}</span></span>
          </label>
        </div>
        <label class="create-field"><span>版本说明</span>
          <input v-model="createForm.label" data-testid="create-label" placeholder="补正包（新包补办 M17）" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="createOpen = false">取消</button>
          <button class="btn primary" data-testid="create-submit" type="submit" :disabled="busy || !createForm.codes.length">
            组建档案包
          </button>
        </div>
      </form>
    </div>

    <!-- 办结待办弹窗 -->
    <div v-if="todoTarget" class="modal-backdrop" data-testid="todo-complete-modal" @click.self="todoTarget = null">
      <form class="modal wide" @submit.prevent="submitCompleteTodo">
        <h3>办理维修待办 · {{ todoTarget.待办编号 }}（{{ todoTarget.对象编号 }}）</h3>
        <p class="card-hint">维修工作台提交补件/更正记录后，系统生成一条「已确认」的补正维修记录（编号默认 {{ todoTarget.对象编号 }}-R1），供新包补办归档。</p>
        <label class="create-field"><span>补正记录编号</span>
          <input v-model="correction.code" data-testid="todo-correction-code" />
        </label>
        <label class="create-field"><span>维修内容（更正）</span>
          <textarea v-model="correction.维修内容" rows="3" data-testid="todo-correction-content"></textarea>
        </label>
        <label class="create-field"><span>更换部件</span>
          <input v-model="correction.更换部件" data-testid="todo-correction-part" />
        </label>
        <label class="create-field"><span>维修人员</span>
          <input v-model="correction.维修人员" data-testid="todo-correction-worker" />
        </label>
        <label class="create-field"><span>更正说明</span>
          <textarea v-model="correction.更正说明" rows="2" data-testid="todo-correction-note"></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="todoTarget = null">取消</button>
          <button class="btn primary" data-testid="todo-complete-submit" type="submit" :disabled="busy">提交补正并办结待办</button>
        </div>
      </form>
    </div>

    <!-- 签收单查看弹窗 -->
    <div v-if="receiptView" class="modal-backdrop" data-testid="receipt-modal" @click.self="receiptView = null">
      <div class="modal">
        <h3>原签收单 · {{ receiptView.签收单号 }}</h3>
        <dl class="kv grid-kv">
          <dt>柜号</dt><dd><span class="cabinet-tag">{{ receiptView.柜号 }}</span></dd>
          <dt>故障编号</dt><dd>{{ receiptView.故障编号 }}</dd>
          <dt>档案包</dt><dd>{{ receiptView.包号 }}（{{ receiptView.包版本 }}）</dd>
          <dt>签收人</dt><dd>{{ receiptView.签收人 }} / {{ receiptView.签收时间 }}</dd>
          <dt>交付查档人</dt><dd>{{ receiptView.签收单已交付查档人 ? `${receiptView.查档人} @ ${receiptView.交付时间}` : '未交付' }}</dd>
          <dt>哈希</dt><dd class="hash">{{ receiptView.哈希 }}</dd>
        </dl>
        <h4>收到材料</h4>
        <ul class="receipt-items">
          <li v-for="item in receiptView.收到材料" :key="item.证据编号">{{ item.证据编号 }}：{{ item.材料名称 }} ×{{ item.数量 }}</li>
        </ul>
        <p class="card-hint">{{ receiptView.签收备注 }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="downloadReceipt(receiptView)">下载签收单</button>
          <button class="btn primary" type="button" @click="receiptView = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 正式档案查看弹窗 -->
    <div v-if="fileView" class="modal-backdrop" data-testid="file-modal" @click.self="fileView = null">
      <div class="modal wide">
        <h3>正式档案 · {{ fileView.档案号 }}</h3>
        <dl class="kv grid-kv">
          <dt>柜号</dt><dd>{{ fileView.柜号 }}</dd>
          <dt>故障编号</dt><dd>{{ fileView.故障编号 }}</dd>
          <dt>来源包</dt><dd>{{ fileView.来源包号 }}（{{ fileView.来源包版本 }}）</dd>
          <dt>关联原签收</dt><dd>{{ fileView.关联签收单号 || '—' }}</dd>
          <dt>归档时间/人</dt><dd>{{ fileView.归档时间 }} / {{ fileView.归档人 }}</dd>
          <dt>归档结论</dt><dd>{{ fileView.归档结论 }}</dd>
        </dl>
        <h4>实际归入的证据</h4>
        <div v-for="m in fileView.成员" :key="m.证据编号" class="detail-member">
          <div class="evidence-head">
            <strong>{{ m.证据编号 }}</strong><span class="badge ok">{{ m.归档时状态 }}</span>
            <span v-if="m.补正自" class="badge warn">补正自 {{ m.补正自 }}</span>
            <span class="muted">{{ m.证据名称 }}</span>
          </div>
          <pre class="snapshot">{{ JSON.stringify(m.归档快照, null, 2) }}</pre>
        </div>
        <div v-if="fileView.补件清单.length">
          <h4>同柜补件 / 缺件</h4>
          <ul class="warning-list">
            <li v-for="s in fileView.补件清单" :key="s.证据编号"><strong>{{ s.证据编号 }}</strong>：{{ s.原因 }}；{{ s.处置 }}</li>
          </ul>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="openCompare(fileView)">比对原签收</button>
          <button class="btn" type="button" @click="downloadFile(fileView)">下载正式档案文件</button>
          <button class="btn primary" type="button" @click="fileView = null">关闭</button>
        </div>
      </div>
    </div>

    <!-- 比对弹窗 -->
    <div v-if="compareData" class="modal-backdrop" data-testid="compare-modal" @click.self="compareData = null">
      <div class="modal wide">
        <h3>原签收 × 实际归档版本 比对</h3>
        <p class="card-hint" v-if="compareData.receipt">
          原签收单 <strong data-testid="compare-receipt-no">{{ compareData.receipt.签收单号 }}</strong>（柜号 {{ compareData.receipt.柜号 }}，
          {{ compareData.receipt.签收时间 }}）
          ↔ 正式档案 <strong data-testid="compare-file-no">{{ compareData.file?.档案号 }}</strong>
        </p>
        <table class="data-table compact" data-testid="compare-table">
          <thead><tr><th>原签收项</th><th>签收时版本</th><th>实际归档版本</th><th>比对结论</th></tr></thead>
          <tbody>
            <tr v-for="(row, i) in compareData.comparison.rows" :key="i" :data-testid="`compare-row-${i}`">
              <td class="wrap">{{ row.原签收项 }}</td>
              <td class="wrap">{{ row.签收时版本 }}</td>
              <td class="wrap">{{ row.实际归档 }}</td>
              <td class="wrap" :class="row.结论.includes('差异') ? 'diff-text' : 'ok-text'">{{ row.结论 }}</td>
            </tr>
          </tbody>
        </table>
        <p class="compare-conclusion" data-testid="compare-conclusion">{{ compareData.comparison.结论 }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="downloadArtifact(packageDownloadUrl('ARC-F18-V1'), '初版包.zip')">下载初版包</button>
          <button v-if="compareData.file" class="btn" type="button"
            @click="downloadFile(compareData.file!)">下载正式档案文件</button>
          <button class="btn primary" type="button" @click="compareData = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  archivePackage as apiArchivePackage,
  compareArchive,
  completeTodo as apiCompleteTodo,
  createPackage as apiCreatePackage,
  dispatchRemedy as apiDispatchRemedy,
  downloadArtifact,
  fileDownloadUrl,
  getArchiveState,
  packageDownloadUrl,
  resetScenario as apiResetScenario,
  retrieveArchive,
  signPackage as apiSignPackage,
  submitPackage as apiSubmitPackage,
  faultDossier,
  type ArchiveFile,
  type ArchivePackage,
  type ArchiveState,
  type CompareResult,
  type Receipt,
  type RetrieveResult,
  type WorkTodo,
} from '@/api/archive'

const route = useRoute()
const state = ref<ArchiveState | null>(null)
const loading = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

const trialForm = ref({ cabinet: 'C18', evidence: 'M16' })
const retrieveResult = ref<RetrieveResult | null>(null)
const trialDone = ref(false)
const isolationFault = ref('F19')
const isolationResult = ref<{ ok: boolean; message: string; dossier?: any } | null>(null)

const detailPkg = ref<ArchivePackage | null>(null)
const signTarget = ref<ArchivePackage | null>(null)
const signForm = ref({ cabinet: 'C18', signer: '档案柜台 陈柜' })
const createOpen = ref(false)
const createForm = ref<{ fault: string; codes: string[]; label: string }>({
  fault: 'F18',
  codes: [],
  label: '补正包（新包补办 M17）',
})
const todoTarget = ref<WorkTodo | null>(null)
const correction = ref({
  code: 'M17-R1',
  维修内容: 'M17 撤回后补正：重新更换闪光控制板并经批次复检合格，复测闪光频率正常，提交更正完工记录',
  更换部件: '闪光控制板 CTRL-220（复检合格批次 B220-2612）',
  维修人员: '维修员 李辙',
  更正说明: '原 CTRL-220 批次 B220-2611 复检不合格已撤回；更换合格批次 B220-2612 并复测通过。',
})
const receiptView = ref<Receipt | null>(null)
const fileView = ref<ArchiveFile | null>(null)
const compareData = ref<CompareResult | null>(null)
const compared = ref(false)

const hasOpenM17Todo = computed(() =>
  (state.value?.todos ?? []).some((t) => t.对象编号 === 'M17' && t.状态 === '待办'),
)
const hasSupplement = computed(() =>
  (state.value?.maintenance ?? []).some((m) => String(m.登记编号 ?? '').startsWith('M17-R') || m.补正自 === 'M17'),
)
const v2Package = computed(() => state.value?.packages.find((p) => p.包号 === 'ARC-F18-V2') ?? null)
const latestFile = computed(() => {
  const files = state.value?.files ?? []
  return files.length ? files.reduce((a, b) => (a.id >= b.id ? a : b)) : null
})

const steps = computed(() => [
  { key: 'trial', no: '1', label: 'C18 试调 M16', done: trialDone.value, active: !trialDone.value },
  { key: 'todo', no: '2', label: 'M17 补件待办办结', done: hasSupplement.value || (state.value?.todos ?? []).some((t) => t.对象编号 === 'M17' && t.状态 === '已办结'), active: trialDone.value && !hasSupplement.value },
  { key: 'newpkg', no: '3', label: '新包补办 M17', done: !!v2Package.value, active: hasSupplement.value && !v2Package.value },
  { key: 'sign', no: '4', label: '柜台签收 C18', done: !!(v2Package.value?.签收单号), active: !!v2Package.value && !v2Package.value?.签收单号 },
  { key: 'archive', no: '5', label: '正式归档', done: !!latestFile.value, active: !!v2Package.value?.签收单号 && !latestFile.value },
  { key: 'compare', no: '6', label: '下载并比对', done: compared.value, active: !!latestFile.value && !compared.value },
])

const memberCandidates = computed(() => {
  const candidates: { code: string; kind: string; label: string }[] = []
  for (const f of state.value?.faults ?? []) {
    candidates.push({ code: String(f.登记编号), kind: '故障', label: String(f.故障现象 ?? '') })
  }
  for (const m of state.value?.maintenance ?? []) {
    candidates.push({
      code: String(m.登记编号),
      kind: '维修',
      label: `${m.status ?? ''} ${String(m.维修内容 ?? '').slice(0, 28)}`,
    })
  }
  return candidates
})

function materialFields(record: any): [string, unknown][] {
  if (!record || typeof record !== 'object') return []
  const prefer = ['登记编号', 'status', '故障时间', '故障现象', '影响范围', '紧急程度', '维修日期', '维修内容', '更换部件', '维修人员', '验收结论', '更正说明', '负责人', '附注']
  const entries: [string, unknown][] = []
  for (const key of prefer) {
    if (record[key] !== undefined && record[key] !== null && record[key] !== '') entries.push([key, record[key]])
  }
  for (const [key, value] of Object.entries(record)) {
    if (!prefer.includes(key) && !['id', 'pending', 'abnormal', '场景', '快照', '打包快照说明'].includes(key)) {
      entries.push([key, value as unknown])
    }
  }
  return entries
}

function packageBadgeClass(status: string): string {
  if (status.includes('已正式归档')) return 'ok'
  if (status.includes('部分归档')) return 'warn'
  if (status === '已签收待归档') return 'info'
  if (status === '已提交柜台') return 'info'
  return 'muted-badge'
}

function packageEvents(pkg: ArchivePackage) {
  return (state.value?.events ?? [])
    .filter((e) => e.包号 === pkg.包号 || (pkg.故障编号 === 'F18' && e.故障编号 === pkg.故障编号))
    .filter((e, i, arr) => arr.findIndex((x) => x.id === e.id) === i)
    .slice(-12)
    .reverse()
}

function flashSuccess(message: string) {
  successMessage.value = message
  window.setTimeout(() => {
    if (successMessage.value === message) successMessage.value = ''
  }, 6000)
}

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    state.value = await getArchiveState()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '归档台账读取失败'
  } finally {
    loading.value = false
  }
}

async function resetScenarioToOpening() {
  if (!window.confirm('将把 F18/C18 联合归档场景恢复到任务书给定的开场状态（清空本轮补正与归档），确定？')) return
  busy.value = true
  errorMessage.value = ''
  try {
    state.value = await apiResetScenario()
    retrieveResult.value = null
    isolationResult.value = null
    compareData.value = null
    trialDone.value = false
    compared.value = false
    flashSuccess('场景已重置为开场：C18 初版包已签收、M17 已撤回、尚未正式归档')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重置失败'
  } finally {
    busy.value = false
  }
}

async function doTrial() {
  busy.value = true
  errorMessage.value = ''
  try {
    retrieveResult.value = await retrieveArchive({
      cabinet: trialForm.value.cabinet.trim(),
      evidence: trialForm.value.evidence.trim(),
      mode: 'trial',
    })
    trialDone.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '试办调阅失败'
  } finally {
    busy.value = false
  }
}

async function doFormal() {
  busy.value = true
  errorMessage.value = ''
  try {
    retrieveResult.value = await retrieveArchive({
      cabinet: trialForm.value.cabinet.trim(),
      evidence: trialForm.value.evidence.trim(),
      mode: 'formal',
    })
    if (retrieveResult.value?.admitted) compared.value = false
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '正式调阅失败'
  } finally {
    busy.value = false
  }
}

async function doIsolation() {
  busy.value = true
  isolationResult.value = null
  try {
    const dossier = await faultDossier(isolationFault.value.trim())
    isolationResult.value = {
      ok: true,
      message: `故障 ${isolationFault.value} 存在归档卷宗，柜号 ${dossier.cabinet ?? '—'}。`,
      dossier,
    }
  } catch (error) {
    isolationResult.value = { ok: false, message: error instanceof Error ? error.message : '查询失败' }
  } finally {
    busy.value = false
  }
}

async function downloadPkg(pkg: ArchivePackage) {
  errorMessage.value = ''
  try {
    await downloadArtifact(packageDownloadUrl(pkg.包号, 'zip'), `${pkg.包号}.zip`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '包文件下载失败'
  }
}

async function downloadReceipt(receipt: Receipt) {
  errorMessage.value = ''
  try {
    await downloadArtifact(`/api/archive/receipts/${encodeURIComponent(receipt.签收单号)}/download?fmt=md`, `${receipt.签收单号}.md`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签收单下载失败'
  }
}

async function downloadFile(file: ArchiveFile) {
  errorMessage.value = ''
  try {
    await downloadArtifact(fileDownloadUrl(file.id, 'zip'), `${file.档案号}.zip`)
    compared.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '档案文件下载失败'
  }
}

function openDetail(pkg: ArchivePackage) {
  detailPkg.value = pkg
}

function openSign(pkg: ArchivePackage) {
  signTarget.value = pkg
  signForm.value = { cabinet: pkg.柜号 || 'C18', signer: '档案柜台 陈柜' }
}

async function submitSign() {
  if (!signTarget.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiSignPackage(signTarget.value.包号, { ...signForm.value })
    signTarget.value = null
    flashSuccess(result.message + (result.warnings?.length ? `；警告：${result.warnings.join('；')}` : ''))
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签收失败'
  } finally {
    busy.value = false
  }
}

async function submitPkg(pkg: ArchivePackage) {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiSubmitPackage(pkg.包号)
    flashSuccess(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交失败'
  } finally {
    busy.value = false
  }
}

async function archivePkg(pkg: ArchivePackage, scope: 'all' | 'valid-only') {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiArchivePackage(pkg.包号, { scope, archiver: '柜台归档员 顾档' })
    flashSuccess(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '归档失败'
  } finally {
    busy.value = false
  }
}

function openCreate() {
  const codes = new Set<string>(['F18', 'M16'])
  const supplement = (state.value?.maintenance ?? []).find((m) => String(m.登记编号 ?? '').startsWith('M17-R'))
  if (supplement) codes.add(String(supplement.登记编号))
  createForm.value = { fault: 'F18', codes: [...codes], label: '补正包（新包补办 M17）' }
  createOpen.value = true
}

async function submitCreate() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiCreatePackage({
      fault: createForm.value.fault.trim(),
      member_codes: createForm.value.codes,
      label: createForm.value.label,
    })
    createOpen.value = false
    flashSuccess(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '建档失败'
  } finally {
    busy.value = false
  }
}

async function dispatchM17() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiDispatchRemedy('F18', { maintenance_code: 'M17', kind: '补件/更正' })
    flashSuccess(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '待办下发失败'
  } finally {
    busy.value = false
  }
}

function openComplete(todo: WorkTodo) {
  todoTarget.value = todo
  correction.value = {
    code: `${todo.对象编号}-R1`,
    维修内容: `${todo.对象编号} 撤回后补正：重新更换相关部件并经复检合格，复测正常，提交更正完工记录`,
    更换部件: '闪光控制板 CTRL-220（复检合格批次 B220-2612）',
    维修人员: '维修员 李辙',
    更正说明: '原批次复检不合格已撤回；更换合格批次并复测通过。',
  }
}

async function submitCompleteTodo() {
  if (!todoTarget.value) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await apiCompleteTodo(todoTarget.value.id, { ...correction.value })
    todoTarget.value = null
    flashSuccess(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '待办办结失败'
  } finally {
    busy.value = false
  }
}

function viewReceipt(receipt: Receipt) {
  receiptView.value = receipt
}

function viewFile(file: ArchiveFile) {
  fileView.value = file
}

async function openCompare(file: ArchiveFile) {
  errorMessage.value = ''
  try {
    const originals = (state.value?.receipts ?? [])
      .filter((r) => r.故障编号 === file.故障编号)
      .sort((a, b) => a.id - b.id)
    const original = originals[0]
    compareData.value = await compareArchive({
      receipt_no: original?.签收单号,
      file_ref: file.id,
      cabinet: file.柜号,
      fault: file.故障编号,
    })
    compared.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '比对失败'
  }
}

function focusFile(archiveNo: string) {
  const file = state.value?.files.find((f) => f.档案号 === archiveNo)
  if (file) fileView.value = file
}

onMounted(async () => {
  await reload()
  const fault = String(route.query.fault ?? '').trim()
  if (fault) {
    trialForm.value.cabinet = fault === 'F18' ? 'C18' : trialForm.value.cabinet
    isolationFault.value = fault
  }
})
</script>

<style scoped>
.archive-page { display: flex; flex-direction: column; gap: 14px; }
.alert { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 0; }
.alert.error { background: #fef3f2; border: 1px solid #fecdca; color: #b42318; }
.alert.success { background: #ecfdf3; border: 1px solid #abefc6; color: #067647; }
.step-bar { list-style: none; display: flex; flex-wrap: wrap; gap: 8px; margin: 0; padding: 0; }
.step { display: flex; align-items: center; gap: 8px; background: #fff; border: 1px solid var(--border); border-radius: 999px; padding: 6px 14px 6px 8px; font-size: 13px; color: var(--muted); }
.step-no { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: #e6ede7; color: #344e40; font-weight: 700; font-size: 12px; }
.step.done { border-color: #708c70; color: #163e32; background: #f1f6ee; }
.step.done .step-no { background: #2f7d4f; color: #fff; }
.step.active { border-color: #ab6e29; box-shadow: 0 0 0 2px rgb(171 110 41 / 18%); color: #7a4a12; }
.arch-grid { display: grid; gap: 14px; }
.arch-grid.two-col { grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); align-items: start; }
.arch-card { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
.arch-card h3 { margin: 0 0 6px; font-size: 16px; color: #193e30; }
.arch-card h3.sub-title { margin-top: 18px; font-size: 15px; }
.card-hint { color: var(--muted); font-size: 12.5px; line-height: 1.7; margin: 4px 0 12px; }
.inline-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
.inline-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.inline-form input { border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; min-width: 130px; }
.inline-actions { display: flex; gap: 8px; }
.todo-actions { margin: 6px 0 10px; }
.data-table.compact th, .data-table.compact td { padding: 8px 9px; font-size: 12.5px; }
.wrap { white-space: normal; min-width: 160px; }
.nowrap { white-space: nowrap; }
.muted { color: var(--muted); font-size: 12px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; line-height: 1.6; background: #eef2f0; color: #445; white-space: nowrap; }
.badge.ok { background: #e7f6ec; color: #176b3a; }
.badge.bad { background: #fdeceb; color: #b42318; }
.badge.warn { background: #fdf3e2; color: #9a5b06; }
.badge.info { background: #e8f0fe; color: #1f4fb0; }
.badge.muted-badge { background: #eef2f0; color: #50665e; }
.cabinet-tag { display: inline-block; background: #173c32; color: #dce9cc; border-radius: 6px; padding: 2px 9px; font-weight: 700; font-family: "IBM Plex Mono", monospace; }
.member-chip { display: inline-block; margin: 1px 3px 1px 0; padding: 1px 7px; border-radius: 6px; font-size: 11.5px; font-family: "IBM Plex Mono", monospace; }
.member-chip.ok { background: #e7f6ec; color: #176b3a; border: 1px solid #b7e2c6; }
.member-chip.bad { background: #fdeceb; color: #b42318; border: 1px solid #f3c2be; text-decoration: line-through; }
.arch-actions { flex-wrap: wrap; gap: 4px 10px; }
.link.danger { color: #b42318; }
.verdict { font-weight: 700; border-radius: 8px; padding: 8px 12px; margin: 12px 0 6px; font-size: 14px; }
.verdict.ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.verdict.bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.result-message { font-size: 13px; margin: 4px 0 8px; }
.receipt-line { font-size: 12.5px; background: #f6f8f5; border-radius: 6px; padding: 8px 10px; margin: 6px 0; }
.evidence-box { border-radius: 8px; padding: 10px 12px; margin: 8px 0; border: 1px solid var(--border); }
.evidence-box.ok { background: #f7fbf8; border-color: #b7e2c6; }
.evidence-box.bad { background: #fef7f6; border-color: #f3c2be; }
.evidence-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
.block-reason { font-size: 13px; color: #912018; margin: 4px 0; }
.warning-list { margin: 8px 0 0; padding-left: 18px; font-size: 12.5px; color: #7a4a12; line-height: 1.7; }
.isolation-result { margin-top: 10px; }
.isolation-result ul { margin: 6px 0 0; padding-left: 18px; font-size: 12.5px; line-height: 1.8; }
.modal.wide { width: min(860px, 100%); }
.kv { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; font-size: 13px; margin: 8px 0; }
.kv dt { color: var(--muted); }
.kv dd { margin: 0; word-break: break-all; }
.grid-kv { grid-template-columns: 110px 1fr; }
.hash, .snapshot { font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 11.5px; }
.snapshot { background: #1e293b; color: #e2e8f0; border-radius: 8px; padding: 10px 12px; max-height: 240px; overflow: auto; white-space: pre-wrap; word-break: break-all; margin: 6px 0 12px; }
.detail-member { border-top: 1px dashed var(--border); padding-top: 10px; margin-top: 10px; }
.event-list { list-style: none; margin: 6px 0; padding: 0; font-size: 12.5px; line-height: 1.8; }
.event-time { font-family: "IBM Plex Mono", monospace; color: var(--muted); margin-right: 8px; }
.event-type { display: inline-block; min-width: 72px; color: #163e32; font-weight: 700; }
.receipt-items { font-size: 13px; line-height: 1.9; padding-left: 18px; }
.member-picker { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 8px; margin: 8px 0 14px; }
.pick-item { display: flex; gap: 8px; align-items: flex-start; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font-size: 12.5px; cursor: pointer; }
.pick-item input { margin-top: 2px; }
textarea { width: 100%; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; resize: vertical; }
.diff-text { color: #b42318; }
.ok-text { color: #067647; }
.compare-conclusion { background: #f1f6ee; border-left: 4px solid #2f7d4f; border-radius: 6px; padding: 10px 12px; font-size: 13px; line-height: 1.8; margin: 12px 0; }
@media (max-width: 720px) {
  .arch-grid.two-col { grid-template-columns: 1fr; }
  .inline-form input { min-width: 100%; flex: 1; }
}
</style>
