"""S11 联合归档开场场景。

业务时点（任务书给定的现状）：

- F18 是已确认故障，F19 与 F18 的故障现象描述完全相同，但故障编号不同；
- M16 是 F18 项下可独立验收通过的完工更换记录（已确认）；
- M17 打包时也是已确认维修，与 F18、M16 一起组成「初版档案文件」ARC-F18-V1；
- 档案员把初版包交到柜台，柜台签收并写入柜号 C18，签收单 RCP-C18-20261124-01
  已交给查档人，但 F18 尚未归入正式档案；
- 签收单交付后，维修员撤回 M17（当前状态「已撤回」）。

本模块只负责构造与幂等安装这些夹具；运行期的归档/补正流程在
``app.services.archive`` 中实现。初版包内的 M17 快照固定为打包时点的
「已确认」内容，永远不被后续补证覆盖。
"""
from __future__ import annotations

import copy
import hashlib
import json
from contextlib import closing
from typing import Any

SCENARIO_TAG = "S11-F18-C18"
FAULT_CODE = "F18"
FAULT_CODE_OTHER = "F19"
CABINET = "C18"
M16_CODE = "M16"
M17_CODE = "M17"
V1_PACKAGE_NO = "ARC-F18-V1"
V1_RECEIPT_NO = "RCP-C18-20261124-01"

# F18 / F19 描述相同（故障现象逐字一致），仅编号与归属不同。
SAME_SYMPTOM = "1号灯器闪光节律异常，夜间无法正常导引"

F18: dict[str, Any] = {
    "id": 18,
    "status": "已确认",
    "pending": False,
    "abnormal": False,
    "故障时间": "2026-11-23 21:15",
    "故障现象": SAME_SYMPTOM,
    "影响范围": "北航道1号灯浮标夜间助航",
    "紧急程度": "高",
    "登记编号": "F18",
    "故障编号": "F18",
    "负责人": "航道值班长 王岸",
    "附注": "2026-11-24 已确认故障；故障编号 F18 是联合归档关联的唯一键。",
    "场景": SCENARIO_TAG,
}

F19: dict[str, Any] = {
    "id": 19,
    "status": "已确认",
    "pending": False,
    "abnormal": False,
    "故障时间": "2026-11-26 19:40",
    "故障现象": SAME_SYMPTOM,
    "影响范围": "南航道3号灯浮标夜间助航",
    "紧急程度": "中",
    "登记编号": "F19",
    "故障编号": "F19",
    "负责人": "航道值班长 李堤",
    "附注": "与 F18 故障描述相同但编号不同；归档材料按故障编号隔离，不得取得 F18 材料。",
    "场景": SCENARIO_TAG,
}

# M16：可独立验收的完工更换记录，开场时仍为已确认。
M16: dict[str, Any] = {
    "id": 16,
    "status": "已确认",
    "pending": False,
    "abnormal": False,
    "维修日期": "2026-11-24",
    "维修内容": "更换1号灯器主LED灯组并完成光强与闪光周期验收，属可独立验收的完工更换记录",
    "更换部件": "LED灯组 LAMP-150（序列号 L150-2611-08）",
    "维修人员": "维修员 周珩",
    "登记编号": "M16",
    "故障编号": "F18",
    "负责人": "维修班长 郑工",
    "附注": "F18 项下 M16，独立验收通过；验收单编号 YS-M16-20261124。",
    "验收结论": "独立验收通过",
    "验收时间": "2026-11-24 15:20",
    "场景": SCENARIO_TAG,
}

# M17：开场现状为已撤回（初版打包之后被维修员撤回）。
M17: dict[str, Any] = {
    "id": 17,
    "status": "已撤回",
    "pending": False,
    "abnormal": True,
    "维修日期": "2026-11-24",
    "维修内容": "更换1号灯器闪光控制板并复测闪光频率（初版打包时点为已确认完工记录）",
    "更换部件": "闪光控制板 CTRL-220（批次 B220-2611）",
    "维修人员": "维修员 李辙",
    "登记编号": "M17",
    "故障编号": "F18",
    "负责人": "维修班长 郑工",
    "附注": "2026-11-25 09:20 维修员撤回：控制板批次复检未过，完工证据暂不成立，待补件或更正。",
    "撤回原因": "更换部件批次复检不合格，维修员主动撤回已确认维修记录",
    "撤回时间": "2026-11-25 09:20:00",
    "场景": SCENARIO_TAG,
}


def canonical(value: Any) -> str:
    """稳定序列化，用于内容哈希与比对。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _member(
    *,
    code: str,
    name: str,
    module: str,
    record_id: int,
    snapshot: dict[str, Any],
    packed_status: str,
) -> dict[str, Any]:
    return {
        "证据编号": code,
        "证据名称": name,
        "来源模块": module,
        "记录id": record_id,
        "业务编号": snapshot.get("登记编号", code),
        "打包时状态": packed_status,
        "快照": copy.deepcopy(snapshot),
        "快照哈希": digest(snapshot),
    }


def build_opening_collections() -> dict[str, list[dict[str, Any]]]:
    """构造开场时刻的全部归档集合（不含运行期产生的档案/待办/调阅）。"""
    # 初版包内 M17 的快照固定为打包时点的已确认版本（不含撤回字段）。
    m17_packed = copy.deepcopy(M17)
    m17_packed.update(
        {
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "撤回原因": None,
            "撤回时间": None,
            "附注": "更换1号灯器闪光控制板并复测闪光频率；初版打包时点已确认。",
            "打包快照说明": "2026-11-24 16:10 初版打包时点的 M17 已确认内容，之后被撤回",
        }
    )

    package_v1: dict[str, Any] = {
        "id": 1,
        "包号": V1_PACKAGE_NO,
        "包类型": "故障维修档案包",
        "故障编号": FAULT_CODE,
        "故障记录id": 18,
        "版本": "初版",
        "版本号": 1,
        "状态": "已签收待归档",
        "柜号": CABINET,
        "打包人": "档案员 林岚",
        "打包时间": "2026-11-24 16:10:00",
        "提交时间": "2026-11-24 17:05:00",
        "签收时间": "2026-11-24 17:42:00",
        "签收单号": V1_RECEIPT_NO,
        "说明": "把已确认故障 F18 与 M16（独立验收通过）、M17（打包时已确认）两项维修记录联合打包的初版档案文件。",
        "成员": [
            _member(
                code="F18",
                name="确认故障上报单",
                module="fault",
                record_id=18,
                snapshot=F18,
                packed_status="已确认",
            ),
            _member(
                code=M16_CODE,
                name="M16 完工更换记录（独立验收通过）",
                module="maintenance",
                record_id=16,
                snapshot=M16,
                packed_status="已确认",
            ),
            _member(
                code=M17_CODE,
                name="M17 完工维修记录（打包时已确认）",
                module="maintenance",
                record_id=17,
                snapshot=m17_packed,
                packed_status="已确认",
            ),
        ],
        "不可变": True,
        "场景": SCENARIO_TAG,
    }
    package_v1["内容哈希"] = digest(
        {
            "包号": package_v1["包号"],
            "故障编号": package_v1["故障编号"],
            "版本号": package_v1["版本号"],
            "成员": [
                {"证据编号": m["证据编号"], "快照哈希": m["快照哈希"]}
                for m in package_v1["成员"]
            ],
        }
    )

    receipt_v1: dict[str, Any] = {
        "id": 1,
        "签收单号": V1_RECEIPT_NO,
        "柜号": CABINET,
        "故障编号": FAULT_CODE,
        "包号": V1_PACKAGE_NO,
        "包版本": "初版",
        "签收人": "档案柜台 陈柜",
        "交单人": "档案员 林岚",
        "签收时间": "2026-11-24 17:42:00",
        "签收地点": "综合档案柜台",
        "收到材料": [
            {"证据编号": "F18", "材料名称": "故障上报确认单 F18", "数量": 1},
            {"证据编号": M16_CODE, "材料名称": "M16 完工更换记录（独立验收通过）", "数量": 1},
            {"证据编号": M17_CODE, "材料名称": "M17 完工维修记录（打包时已确认）", "数量": 1},
        ],
        "签收备注": "包装完好、清单与实物一致；写入柜号 C18；材料已签收，尚未归入正式档案。",
        "签收单已交付查档人": True,
        "交付时间": "2026-11-25 08:20:00",
        "查档人": "查档人 赵查",
        "状态": "已签收（原单不可更改）",
        "场景": SCENARIO_TAG,
    }
    receipt_v1["哈希"] = digest(
        {
            "签收单号": receipt_v1["签收单号"],
            "柜号": receipt_v1["柜号"],
            "故障编号": receipt_v1["故障编号"],
            "包号": receipt_v1["包号"],
            "收到材料": receipt_v1["收到材料"],
            "签收时间": receipt_v1["签收时间"],
        }
    )

    events = [
        {"id": 1, "时间": "2026-11-24 16:10:00", "类型": "组建档案包", "故障编号": FAULT_CODE,
         "包号": V1_PACKAGE_NO, "操作人": "档案员 林岚",
         "内容": "将 F18 确认故障与 M16、M17 两项已确认维修记录打包为初版档案文件 ARC-F18-V1。"},
        {"id": 2, "时间": "2026-11-24 17:05:00", "类型": "提交柜台", "故障编号": FAULT_CODE,
         "包号": V1_PACKAGE_NO, "操作人": "档案员 林岚",
         "内容": "初版档案包提交综合档案柜台。"},
        {"id": 3, "时间": "2026-11-24 17:42:00", "类型": "柜台签收", "故障编号": FAULT_CODE,
         "包号": V1_PACKAGE_NO, "柜号": CABINET, "签收单号": V1_RECEIPT_NO,
         "操作人": "档案柜台 陈柜",
         "内容": "柜台签收初版包并写入柜号 C18，出具签收单 RCP-C18-20261124-01；尚未归入正式档案。"},
        {"id": 4, "时间": "2026-11-25 08:20:00", "类型": "交付签收单", "故障编号": FAULT_CODE,
         "签收单号": V1_RECEIPT_NO, "柜号": CABINET, "操作人": "档案柜台 陈柜",
         "内容": "签收单已交给查档人 赵查，查档人可凭 C18 申请调阅。"},
        {"id": 5, "时间": "2026-11-25 09:20:00", "类型": "维修撤回", "故障编号": FAULT_CODE,
         "证据编号": M17_CODE, "操作人": "维修员 李辙",
         "内容": "M17 被维修员撤回（批次复检未过），当前状态变为已撤回；柜台尚未完成 F18 归档。"},
    ]

    return {
        "archive": [package_v1],
        "archive_receipts": [receipt_v1],
        "archive_files": [],
        "archive_retrievals": [],
        "work_todos": [],
        "archive_events": events,
    }


def install_s11_scenario(store) -> None:
    """全新库时写入开场夹具；已有 archive 集合（可能已被流程使用）则不动。"""
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for module, rows in (("fault", [F18, F19]), ("maintenance", [M16, M17])):
            existing = store.read(db, module)
            codes = {str(r.get("登记编号")) for r in existing}
            changed = False
            for row in rows:
                if str(row["登记编号"]) not in codes:
                    existing.append(copy.deepcopy(row))
                    changed = True
            if changed:
                db.execute(
                    "INSERT INTO modules(name, records) VALUES (?,?) "
                    "ON CONFLICT(name) DO UPDATE SET records=excluded.records",
                    (module, json.dumps(existing, ensure_ascii=False)),
                )
        if not store.read(db, "archive"):
            for name, rows in build_opening_collections().items():
                db.execute(
                    "INSERT OR IGNORE INTO modules(name, records) VALUES (?,?)",
                    (name, json.dumps(rows, ensure_ascii=False)),
                )
