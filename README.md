# 航标巡检调度中心

接收巡检任务请求，分配可过期的航道巡检租约并核对完成回执与设备状态上报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 航标登记 | `beacon` | 航标 | 航标编号、航标类型、安装位置 |
| 航段划分 | `waterway` | 航段 | 航段名称、起点坐标、终点坐标 |
| 巡检路线 | `route` | 巡检路线 | 路线名称、包含航段、巡检周期 |
| 巡检排期 | `schedule` | 巡检排期 | 计划日期、巡检路线、船员班组 |
| 船员档案 | `crew` | 船员 | 船员姓名、技术等级、证书编号 |
| 巡检报告 | `inspection` | 巡检报告 | 报告日期、巡检路线、巡检结果 |
| 维修记录 | `maintenance` | 维修记录 | 维修日期、维修内容、更换部件 |
| 故障上报 | `fault` | 故障上报 | 故障时间、故障现象、影响范围 |
| 备件管理 | `sparepart` | 备件 | 备件名称、规格型号、现有数量 |
| 气象记录 | `weather` | 气象记录 | 记录日期、风速风向、浪高等级 |
| 船舶轨迹 | `vessel` | 船舶轨迹 | 船舶名称、轨迹时间、途经航段 |
| 航行通告 | `notice` | 航行通告 | 通告编号、发布单位、发布时间 |
| 灯光检测 | `light` | 灯光检测 | 检测日期、光强读数、闪烁频率 |
| 电源状态 | `power` | 电源状态 | 航标编号、电池电压、太阳能板功率 |
| 信号测试 | `signal` | 信号测试 | 测试时间、信号频率、信号强度 |
| 浮标定位 | `position` | 浮标定位 | 浮标编号、当前经度、当前纬度 |
| 塔台巡检 | `tower` | 塔台巡检 | 塔台编号、结构评估、防腐状态 |
| 电池日志 | `battery` | 电池日志 | 电池编号、安装日期、预期寿命 |
| 太阳能板 | `panel` | 太阳能板 | 板体编号、额定功率、清洁日期 |
| 通信检查 | `commcheck` | 通信检查 | 检查时间、通信设备、信号质量 |

## 联合归档：故障维修档案包（S11）

在「维修记录单表下载」之外，新增按**故障编号**联合归档的能力：把已确认故障与对应维修记录冻结打包为
**故障维修档案包**，档案员凭包交柜台签收并写入柜号，柜台完成正式归档后，查档人可按柜号试办/正式调阅，
补证以新包办理。前端入口为左侧导航「联合归档」(`/archive`)；「故障上报」页内嵌档案包受理入口，
「维修记录」页内嵌 M17 补件/更正待办面板。

### 开场场景（服务首次启动自动写入，`POST /api/archive/scenario/reset` 可还原）

- `F18`：已确认故障；`F19` 与 `F18` 的故障现象描述**逐字相同**但故障编号不同；
- `M16`（maintenance#16）：F18 项下**独立验收通过**的完工更换记录，开场仍为「已确认」；
- `M17`（maintenance#17）：初版打包时为「已确认」，签收单交付查档人后被维修员**撤回**（当前「已撤回」）；
- 初版包 `ARC-F18-V1` 含 F18/M16/M17 的**冻结快照**（包内 M17 固定为打包时已确认版本），
  柜台已签收并写入柜号 `C18`，原签收单 `RCP-C18-20261124-01` 已交付查档人，**尚未正式归档**。

### 业务不变量（由 `app/services/archive.py` 强制）

1. 材料只按故障编号关联：`F19` 查 F18 卷宗/调阅一律 404；`C18 + fault=F19` 交叉请求 403；
2. 初版包内容、柜号绑定、原签收单只追加不覆盖；补正生成新包 `ARC-F18-V2`、新签收单与新正式档案；
3. M17 撤回后，任何新归档都不会把初版包里的 M17 当作有效完工证据：
   - 对含失效成员的包执行 `scope=all` 整包归档返回 409；
   - `scope=valid-only` 只归档当前「已确认」证据（M16 与 F18），失效项列入「同柜补件」并自动下发待办；
4. `GET /api/archive/retrieve?cabinet=C18&evidence=M16&mode=trial` 可在归档前实际试办，
   返回 M16 完整材料与 M17 失效警示；`mode=formal` 只返回正式档案中的实际归入版本（未归档时 409）；
5. 归档缺件/办结结果通过 `work_todos` 向维修工作台下发 `M17` 补件/更正待办；
   办结 `POST /api/archive/todos/{id}/complete` 生成补正记录 `M17-R1`（已确认、`补正自=M17`），
   随后用新包 `[F18, M16, M17-R1]` 补办、签收 C18、正式归档，生成 `DA-F18-C18-01`；
6. 下载：`GET /api/archive/packages/ARC-F18-V1/download?fmt=zip`（初版包，含冻结证据与原签收）、
   `GET /api/archive/files/{id}/download?fmt=zip`（正式档案文件，含实际归入版本与比对）、
   `GET /api/archive/compare?receipt_no=RCP-C18-20261124-01&file_ref=1`（原签收 × 实际归档比对）。
   另有 `fmt=json|md` 与签收单下载接口。

### 一键验收 walkthrough

```bash
# 后端先启动（cd backend && ./run.sh），然后：
python3 -I scripts/s11_walkthrough.py            # 64 项断言，覆盖规定办理顺序与两条归档分支
python3 -I scripts/s11_walkthrough.py --keep-state  # 结束后保留办完状态
```

脚本会自行重置开场场景，依次完成：C18 试调 M16 → F19 隔离核验 → 下载初版包/原签收留哈希 →
下发并办结 M17 待办（生成 M17-R1）→ 新包 V2 提交/签收 C18 → 拒绝 V1 整包归档 → V2 正式归档 →
正式调阅与原签收比对 → 补证后重下初版包/签收验证哈希不变 → M16 单独归档+同柜补件分支 → 重置回开场。
下载产物保存在 `/tmp/s11-out/`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
