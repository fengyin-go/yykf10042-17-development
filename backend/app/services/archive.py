"""联合归档领域服务：故障维修档案包的组建、柜台签收、试调阅、正式归档与补正待办。

核心不变量（来自 S11 任务书）：

1. 档案材料一律按「故障编号」关联；描述相同的 F19 拿不到 F18 的任何材料；
2. 初版包内容、柜号 C18 绑定与原签收单只追加、不覆盖；补证生成新包/新档案；
3. M17 撤回后，任何新归档都不得把初版包里的 M17 当作有效完工证据；
   只有当前 status=已确认 的记录才能作为有效证据归入；
4. 按 C18 可先「试办调阅」取得独立通过的 M16；正式调阅只返回实际归档版本；
5. 归档缺件时向维修工作台下发 M17 补件/更正待办，办结产生补正记录并以新包补办。
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.scenario import (
    CABINET,
    FAULT_CODE,
    F18,
    F19,
    M16,
    M17,
    SCENARIO_TAG,
    build_opening_collections,
    digest,
)
from app.services import archive_artifacts as art
from app.store import store

PACKAGE_COLLECTION = "archive"
RECEIPT_COLLECTION = "archive_receipts"
FILE_COLLECTION = "archive_files"
RETRIEVAL_COLLECTION = "archive_retrievals"
TODO_COLLECTION = "work_todos"
EVENT_COLLECTION = "archive_events"

# 一次归档流程可能同时读写的全部集合（单连接事务，避免跨连接写锁）。
ALL_COLLECTIONS = (
    PACKAGE_COLLECTION,
    RECEIPT_COLLECTION,
    FILE_COLLECTION,
    RETRIEVAL_COLLECTION,
    TODO_COLLECTION,
    EVENT_COLLECTION,
    "fault",
    "maintenance",
)


class ArchiveError(Exception):
    """业务可预期错误，由路由层映射为对应 HTTP 状态。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _as_text(value: Any) -> str:
    return str(value or "").strip()


class ArchiveService:
    # ---------- 读取与视图 ----------

    def state(self) -> dict[str, Any]:
        return {
            "ok": True,
            "scenario": SCENARIO_TAG,
            "cabinet_default": CABINET,
            "packages": [self.enrich_package(p) for p in store.rows(PACKAGE_COLLECTION)],
            "receipts": list(store.rows(RECEIPT_COLLECTION)),
            "files": list(store.rows(FILE_COLLECTION)),
            "todos": list(store.rows(TODO_COLLECTION)),
            "retrievals": list(store.rows(RETRIEVAL_COLLECTION)),
            "events": list(store.rows(EVENT_COLLECTION)),
            "faults": [
                f
                for f in store.rows("fault")
                if f.get("登记编号") in (FAULT_CODE, "F19")
            ],
            "maintenance": [
                m for m in store.rows("maintenance") if m.get("故障编号") == FAULT_CODE
            ],
        }

    def list_packages(
        self, *, fault: str | None = None, cabinet: str | None = None
    ) -> list[dict[str, Any]]:
        rows = store.rows(PACKAGE_COLLECTION)
        if fault:
            rows = [p for p in rows if p.get("故障编号") == fault]
        if cabinet:
            rows = [p for p in rows if p.get("柜号") == cabinet]
        return [self.enrich_package(p) for p in rows]

    def get_package(self, package_ref: str | int) -> dict[str, Any]:
        pkg = self._find_package(store.rows(PACKAGE_COLLECTION), package_ref)
        if pkg is None:
            raise ArchiveError(f"档案包不存在：{package_ref}", 404)
        return self.enrich_package(pkg)

    def list_receipts(self) -> list[dict[str, Any]]:
        return list(store.rows(RECEIPT_COLLECTION))

    def get_receipt(self, receipt_no: str) -> dict[str, Any]:
        receipt = self._find_receipt(store.rows(RECEIPT_COLLECTION), receipt_no)
        if receipt is None:
            raise ArchiveError(f"签收单不存在：{receipt_no}", 404)
        return receipt

    def list_files(self) -> list[dict[str, Any]]:
        return list(store.rows(FILE_COLLECTION))

    def get_file(self, file_ref: str | int) -> dict[str, Any]:
        fa = self._find_file(store.rows(FILE_COLLECTION), file_ref)
        if fa is None:
            raise ArchiveError(f"正式档案文件不存在：{file_ref}", 404)
        return fa

    def list_todos(self, *, status: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows(TODO_COLLECTION)
        if status:
            rows = [t for t in rows if t.get("状态") == status]
        return list(rows)

    def list_retrievals(self) -> list[dict[str, Any]]:
        return list(store.rows(RETRIEVAL_COLLECTION))

    def dossier(self, fault_code: str) -> dict[str, Any]:
        fault = self._find_fault(store.rows("fault"), fault_code)
        packages = [
            self.enrich_package(p)
            for p in store.rows(PACKAGE_COLLECTION)
            if p.get("故障编号") == fault_code
        ]
        if not packages:
            if fault is None:
                raise ArchiveError(f"故障编号 {fault_code} 不存在", 404)
            # F19 与 F18 描述相同，但按故障编号隔离：F19 名下没有任何归档材料。
            raise ArchiveError(
                f"故障编号 {fault_code} 名下没有任何故障维修档案包、签收或正式归档材料；"
                "归档材料按故障编号关联，描述相同的其他故障不能取得本故障的任何材料。",
                404,
            )
        receipts = [
            r
            for r in store.rows(RECEIPT_COLLECTION)
            if r.get("故障编号") == fault_code
        ]
        files = [f for f in store.rows(FILE_COLLECTION) if f.get("故障编号") == fault_code]
        todos = [t for t in store.rows(TODO_COLLECTION) if t.get("关联故障编号") == fault_code]
        events = [e for e in store.rows(EVENT_COLLECTION) if e.get("故障编号") == fault_code]
        retrievals = [
            r for r in store.rows(RETRIEVAL_COLLECTION) if r.get("故障编号") == fault_code
        ]
        cabinet = next((p.get("柜号") for p in packages if p.get("柜号")), None)
        return {
            "ok": True,
            "fault": fault,
            "cabinet": cabinet,
            "packages": packages,
            "receipts": receipts,
            "files": files,
            "todos": todos,
            "events": events,
            "retrievals": retrievals,
        }

    def cabinet_view(self, cabinet: str) -> dict[str, Any]:
        packages = [p for p in store.rows(PACKAGE_COLLECTION) if p.get("柜号") == cabinet]
        receipts = [r for r in store.rows(RECEIPT_COLLECTION) if r.get("柜号") == cabinet]
        if not packages and not receipts:
            raise ArchiveError(f"柜号 {cabinet} 没有签收记录或档案包", 404)
        fault_code = (packages[0] if packages else receipts[0]).get("故障编号")
        files = [f for f in store.rows(FILE_COLLECTION) if f.get("柜号") == cabinet]
        todos = [
            t
            for t in store.rows(TODO_COLLECTION)
            if t.get("柜号") == cabinet or t.get("关联故障编号") == fault_code
        ]
        events = [
            e
            for e in store.rows(EVENT_COLLECTION)
            if e.get("柜号") == cabinet or e.get("故障编号") == fault_code
        ]
        return {
            "ok": True,
            "cabinet": cabinet,
            "fault": fault_code,
            "packages": [self.enrich_package(p) for p in packages],
            "receipts": receipts,
            "files": files,
            "todos": todos,
            "events": events,
        }

    def compare(
        self,
        *,
        receipt_no: str | None = None,
        file_ref: str | int | None = None,
        cabinet: str | None = None,
        fault: str | None = None,
    ) -> dict[str, Any]:
        receipt = None
        if receipt_no:
            receipt = self.get_receipt(receipt_no)
        elif cabinet or fault:
            pool = store.rows(RECEIPT_COLLECTION)
            if cabinet:
                pool = [r for r in pool if r.get("柜号") == cabinet]
            if fault:
                pool = [r for r in pool if r.get("故障编号") == fault]
            # 未指定签收单时，默认比对「原签收」（最早一单，即交给查档人的 C18 签收单）。
            receipt = sorted(pool, key=lambda r: r.get("id", 0))[0] if pool else None
        fa = None
        if file_ref is not None:
            fa = self.get_file(file_ref)
        elif cabinet or fault:
            pool = store.rows(FILE_COLLECTION)
            if cabinet:
                pool = [f for f in pool if f.get("柜号") == cabinet]
            if fault:
                pool = [f for f in pool if f.get("故障编号") == fault]
            # 实际归档版本取最新一份正式档案。
            fa = sorted(pool, key=lambda f: f.get("id", 0))[-1] if pool else None
        if receipt is None and fa is None:
            raise ArchiveError("需要提供签收单号、档案号或柜号/故障编号以进行比对", 400)
        # 始终按本次解析到的「指定签收单 × 指定正式档案」重新比对。
        # 档案文件内固化的「比对」是归档当时与其来源签收单的随卷比对，
        # 不能替代「原签收（初版 C18 签收单）vs 实际归档版本」的跨版本比对。
        comparison = self._build_comparison(
            receipt,
            (fa or {}).get("成员", []),
            (fa or {}).get("补件清单", []),
        )
        return {"ok": True, "receipt": receipt, "file": fa, "comparison": comparison}

    # ---------- 调阅（试办 / 正式） ----------

    def retrieve(
        self,
        *,
        cabinet: str | None = None,
        fault: str | None = None,
        evidence: str | None = None,
        mode: str = "trial",
        operator: str = "查档人",
    ) -> dict[str, Any]:
        mode = (mode or "trial").strip()
        if mode not in ("trial", "formal"):
            raise ArchiveError("调阅模式只能是 trial（试办调阅）或 formal（正式调阅）", 400)
        cabinet = _as_text(cabinet) or None
        fault = _as_text(fault) or None
        evidence = _as_text(evidence) or None

        packages = store.rows(PACKAGE_COLLECTION)
        receipts = store.rows(RECEIPT_COLLECTION)
        files = store.rows(FILE_COLLECTION)

        pkg: dict[str, Any] | None = None
        receipt: dict[str, Any] | None = None
        case_fault: str | None = None
        effective_cabinet = cabinet

        if cabinet:
            cab_pkgs = [p for p in packages if p.get("柜号") == cabinet]
            cab_rcpts = [r for r in receipts if r.get("柜号") == cabinet]
            if not cab_pkgs and not cab_rcpts:
                self._log_retrieval(
                    cabinet=cabinet, fault=fault or "", evidence=evidence,
                    mode=mode, result="柜号不存在", operator=operator,
                )
                raise ArchiveError(f"柜号 {cabinet} 没有签收记录或档案包，无法调阅", 404)
            case_fault = (cab_pkgs[0] if cab_pkgs else cab_rcpts[0]).get("故障编号")
            if fault and fault != case_fault:
                self._log_retrieval(
                    cabinet=cabinet, fault=fault, evidence=evidence,
                    mode=mode, result="跨故障编号拒绝", operator=operator,
                )
                raise ArchiveError(
                    f"柜号 {cabinet} 归属于故障编号 {case_fault}，与请求的 {fault} 不一致；"
                    "归档材料按故障编号关联，禁止跨故障调取",
                    403,
                )
            chosen = self._choose_package(cab_pkgs, evidence)
            pkg = chosen
            if pkg is not None:
                receipt = self._receipt_for_pkg(receipts, pkg)
            else:
                receipt = sorted(cab_rcpts, key=lambda r: r.get("id", 0))[-1]
        elif fault:
            fp = [p for p in packages if p.get("故障编号") == fault]
            if not fp:
                self._log_retrieval(
                    cabinet=None, fault=fault, evidence=evidence,
                    mode=mode, result="故障无档案材料", operator=operator,
                )
                raise ArchiveError(
                    f"故障编号 {fault} 没有任何档案包或归档材料；"
                    "描述相同的其他故障（如 F19）不得取得 F18 的任何材料",
                    404,
                )
            case_fault = fault
            pkg = self._choose_package(fp, evidence)
            receipt = self._receipt_for_pkg(receipts, pkg) if pkg else None
            effective_cabinet = (pkg or {}).get("柜号")
        else:
            raise ArchiveError("调阅必须提供柜号 cabinet 或故障编号 fault", 400)

        if mode == "formal":
            fa = self._latest_file(files, cabinet=effective_cabinet, fault=case_fault)
            if fa is None:
                self._log_retrieval(
                    cabinet=effective_cabinet, fault=case_fault or "", evidence=evidence,
                    mode=mode, result="尚未正式归档", operator=operator,
                )
                raise ArchiveError(
                    f"故障 {case_fault} / 柜号 {effective_cabinet} 尚未完成正式归档，"
                    "没有实际归入版本可供正式调阅；可先按柜号进行试办调阅",
                    409,
                )
            return self._formal_retrieval_result(
                fa=fa, receipt=receipt, evidence=evidence, operator=operator,
                cabinet=effective_cabinet, case_fault=case_fault,
            )

        # 试办调阅：以柜台已签收的原包为线索，用业务记录当前效力判定能否提供。
        assert pkg is not None
        assessment = []
        materials: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        for m in pkg.get("成员", []):
            live = store.find(m["来源模块"], m["记录id"])
            verdict = self._verdict(m, live)
            assessment.append(
                {
                    "证据编号": m["证据编号"],
                    "证据名称": m["证据名称"],
                    "包号": pkg["包号"],
                    "版本": pkg["版本"],
                    "打包时状态": m["打包时状态"],
                    "当前状态": verdict["状态"],
                    "当前有效": verdict["有效"],
                    "效力说明": verdict["原因"],
                }
            )
            if evidence and m["证据编号"] != evidence:
                continue
            item = {
                "证据编号": m["证据编号"],
                "证据名称": m["证据名称"],
                "包号": pkg["包号"],
                "版本": pkg["版本"],
                "打包时状态": m["打包时状态"],
                "当前状态": verdict["状态"],
                "当前有效": verdict["有效"],
                "效力说明": verdict["原因"],
                "材料记录": live,
                "包内冻结快照": m.get("快照"),
                "快照哈希": m.get("快照哈希"),
            }
            (materials if verdict["有效"] else blocked).append(item)

        target = evidence or "（全部）"
        # 指定证据时命中且当前有效才算准予；不指定时只要存在可提供的有效材料即可。
        admitted = bool(materials)
        warnings: list[str] = []
        for a in assessment:
            if not a["当前有效"]:
                warnings.append(
                    f"{a['证据编号']}：{a['效力说明']}；旧签收单 {receipt.get('签收单号') if receipt else ''} "
                    "只证明柜台曾按初版收到该材料，不证明其已归档为有效证据。"
                )
        if pkg.get("状态") not in ("已正式归档",) and not any(
            f.get("来源包号") == pkg["包号"] for f in files
        ):
            warnings.append(
                f"柜号 {effective_cabinet}（故障 {case_fault}）尚未完成正式归档，"
                "本次为试办调阅，提供的材料不替代正式档案。"
            )
        result = {
            "ok": True,
            "调阅性质": "试办调阅（补正前核验）",
            "mode": "trial",
            "admitted": admitted,
            "cabinet": effective_cabinet,
            "fault": case_fault,
            "evidence": target,
            "package": {
                "包号": pkg["包号"],
                "版本": pkg["版本"],
                "状态": pkg["状态"],
                "柜号": pkg.get("柜号"),
            },
            "receipt": receipt,
            "package_assessment": assessment,
            "materials": materials,
            "blocked": blocked,
            "warnings": warnings,
            "message": (
                f"按柜号 {effective_cabinet} 试调阅 {target}：{len(materials)} 份材料可即时提供，"
                f"{len(blocked)} 份因状态失效被阻止。"
                if evidence
                else f"按柜号 {effective_cabinet} 试办调阅：{len(materials)} 份有效，{len(blocked)} 份失效。"
            ),
        }
        self._log_retrieval(
            cabinet=effective_cabinet, fault=case_fault or "", evidence=evidence or "",
            mode="trial",
            result="准予提供" if admitted else "阻止/无有效材料",
            operator=operator,
        )
        return result

    def _formal_retrieval_result(
        self,
        *,
        fa: dict[str, Any],
        receipt: dict[str, Any] | None,
        evidence: str | None,
        operator: str,
        cabinet: str | None,
        case_fault: str | None,
    ) -> dict[str, Any]:
        filed = fa.get("成员", [])
        supplements = fa.get("补件清单", [])
        materials: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        for m in filed:
            if evidence and m["证据编号"] != evidence and m.get("补正自") != evidence:
                continue
            materials.append(
                {
                    "证据编号": m["证据编号"],
                    "证据名称": m["证据名称"],
                    "归档档案号": fa["档案号"],
                    "归档时状态": m.get("归档时状态"),
                    "材料记录": m.get("归档快照"),
                    "快照哈希": m.get("快照哈希"),
                    "补正自": m.get("补正自"),
                }
            )
        if evidence and not materials:
            sup = next((s for s in supplements if s["证据编号"] == evidence), None)
            blocked.append(
                {
                    "证据编号": evidence,
                    "当前有效": False,
                    "效力说明": (sup or {}).get("原因")
                    or f"{evidence} 不在正式档案 {fa['档案号']} 的实际归入版本中",
                    "补件处置": (sup or {}).get("处置"),
                }
            )
        result = {
            "ok": True,
            "调阅性质": "正式调阅（实际归档版本）",
            "mode": "formal",
            "admitted": bool(materials),
            "cabinet": fa.get("柜号") or cabinet,
            "fault": fa.get("故障编号") or case_fault,
            "evidence": evidence or "（全部）",
            "archive_file": {
                "id": fa["id"],
                "档案号": fa["档案号"],
                "归档时间": fa.get("归档时间"),
                "归档人": fa.get("归档人"),
                "归档结论": fa.get("归档结论"),
            },
            "receipt": receipt,
            "materials": materials,
            "blocked": blocked,
            "comparison": fa.get("比对"),
            "message": f"正式档案 {fa['档案号']} 中实际归入 {len(filed)} 份有效证据。",
        }
        self._log_retrieval(
            cabinet=fa.get("柜号") or cabinet, fault=fa.get("故障编号") or case_fault or "",
            evidence=evidence or "", mode="formal",
            result="准予正式调阅" if materials else "目标证据未归入",
            operator=operator,
        )
        return result

    # ---------- 建档 / 提交 / 签收 ----------

    def build_package(self, payload: dict[str, Any]) -> dict[str, Any]:
        fault_code = _as_text(payload.get("fault") or payload.get("故障编号"))
        if not fault_code:
            raise ArchiveError("组建档案包必须指定故障编号 fault", 400)
        with store.transaction(*ALL_COLLECTIONS) as data:
            fault = self._find_fault(data["fault"], fault_code)
            if fault is None:
                raise ArchiveError(f"故障编号 {fault_code} 不存在，不能组建档案包", 404)
            if fault.get("status") != "已确认":
                raise ArchiveError(
                    f"故障 {fault_code} 当前状态为「{fault.get('status')}」，只有已确认故障可联合归档",
                    400,
                )
            codes = payload.get("member_codes") or payload.get("证据编号") or []
            if isinstance(codes, str):
                codes = [codes]
            codes = [_as_text(c) for c in codes if _as_text(c)]
            if not codes:
                codes = [
                    str(m.get("登记编号"))
                    for m in data["maintenance"]
                    if m.get("故障编号") == fault_code and m.get("status") == "已确认"
                ]
            members: list[dict[str, Any]] = []
            for code in codes:
                # 维修证据只按维修登记编号/数字 id 精确解析；不能按「故障编号」反查，
                # 否则请求 F18 会误命中故障编号同为 F18 的维修记录 M16。
                record = self._find_maintenance_by_code(data["maintenance"], code)
                source_module = "maintenance"
                if record is None:
                    record = self._find_fault(data["fault"], code)
                    source_module = "fault"
                if record is None:
                    raise ArchiveError(f"证据 {code}（故障或维修记录）不存在，不能装入档案包", 404)
                if source_module == "maintenance":
                    link = record.get("故障编号")
                    if link and link != fault_code:
                        raise ArchiveError(
                            f"维修记录 {code} 关联故障编号 {link}，不属于 {fault_code}；"
                            "禁止跨故障编号打包材料",
                            403,
                        )
                members.append(self._make_member(record, packed_status=str(record.get("status", ""))))
            if not members:
                raise ArchiveError("没有可打包的维修记录（需要已确认维修或显式指定证据编号）", 400)

            packages = data[PACKAGE_COLLECTION]
            version = max(
                (int(p.get("版本号", 0)) for p in packages if p.get("故障编号") == fault_code),
                default=0,
            ) + 1
            pkg_id = max((int(p.get("id", 0)) for p in packages), default=0) + 1
            label = _as_text(payload.get("label") or payload.get("版本名称")) or (
                "初版" if version == 1 else f"补正包 V{version}"
            )
            pkg: dict[str, Any] = {
                "id": pkg_id,
                "包号": f"ARC-{fault_code}-V{version}",
                "包类型": "故障维修档案包",
                "故障编号": fault_code,
                "故障记录id": fault.get("id"),
                "版本": label,
                "版本号": version,
                "状态": "已建包",
                "柜号": None,
                "打包人": _as_text(payload.get("operator") or payload.get("打包人")) or "档案员 林岚",
                "打包时间": now_str(),
                "提交时间": None,
                "签收时间": None,
                "签收单号": None,
                "说明": _as_text(payload.get("note") or payload.get("说明"))
                or f"档案员按故障编号 {fault_code} 联合确认故障与 {len(members)} 项维修记录组建的{label}。",
                "成员": members,
                "不可变": True,
                "场景": SCENARIO_TAG,
            }
            pkg["内容哈希"] = digest(
                {
                    "包号": pkg["包号"],
                    "故障编号": fault_code,
                    "版本号": version,
                    "成员": [
                        {"证据编号": m["证据编号"], "快照哈希": m["快照哈希"]} for m in members
                    ],
                }
            )
            packages.append(pkg)
            self._add_event(
                data, "组建档案包", fault_code=fault_code, package_no=pkg["包号"],
                operator=pkg["打包人"],
                content=f"组建{label} {pkg['包号']}：{ '、'.join(m['证据编号'] for m in members) }。",
            )
            return {"ok": True, "message": f"档案包 {pkg['包号']} 已组建（{len(members)} 份证据，冻结快照）",
                    "package": self.enrich_package(pkg, data)}

    def submit_package(self, package_ref: str | int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        with store.transaction(*ALL_COLLECTIONS) as data:
            pkg = self._find_package(data[PACKAGE_COLLECTION], package_ref)
            if pkg is None:
                raise ArchiveError(f"档案包不存在：{package_ref}", 404)
            if pkg.get("状态") != "已建包":
                raise ArchiveError(f"档案包 {pkg['包号']} 当前状态为「{pkg.get('状态')}」，不能重复提交柜台", 400)
            pkg["状态"] = "已提交柜台"
            pkg["提交时间"] = now_str()
            operator = _as_text(payload.get("operator")) or pkg.get("打包人")
            self._add_event(
                data, "提交柜台", fault_code=pkg["故障编号"], package_no=pkg["包号"],
                operator=operator, content=f"档案员将 {pkg['包号']} 提交综合档案柜台。",
            )
            return {"ok": True, "message": f"{pkg['包号']} 已提交柜台，等待签收",
                    "package": self.enrich_package(pkg, data)}

    def sign_package(self, package_ref: str | int, payload: dict[str, Any]) -> dict[str, Any]:
        cabinet = _as_text(payload.get("cabinet") or payload.get("柜号"))
        if not cabinet:
            raise ArchiveError("柜台签收必须写入柜号 cabinet", 400)
        signer = _as_text(payload.get("signer") or payload.get("签收人")) or "档案柜台 陈柜"
        with store.transaction(*ALL_COLLECTIONS) as data:
            pkg = self._find_package(data[PACKAGE_COLLECTION], package_ref)
            if pkg is None:
                raise ArchiveError(f"档案包不存在：{package_ref}", 404)
            if pkg.get("状态") not in ("已提交柜台", "已建包"):
                raise ArchiveError(
                    f"档案包 {pkg['包号']} 当前状态为「{pkg.get('状态')}」，不能签收", 400
                )
            for other in data[PACKAGE_COLLECTION]:
                if other.get("柜号") == cabinet and other.get("故障编号") != pkg["故障编号"]:
                    raise ArchiveError(
                        f"柜号 {cabinet} 已绑定故障编号 {other.get('故障编号')}，"
                        f"不能再为 {pkg['故障编号']} 写入同一柜号",
                        409,
                    )
            receipts = data[RECEIPT_COLLECTION]
            receipt_id = max((int(r.get("id", 0)) for r in receipts), default=0) + 1
            date_compact = now_str()[:10].replace("-", "")
            receipt_no = _as_text(payload.get("receipt_no")) or f"RCP-{cabinet}-{date_compact}-{receipt_id:02d}"
            if self._find_receipt(receipts, receipt_no) is not None:
                raise ArchiveError(f"签收单号 {receipt_no} 已存在", 409)
            items = [
                {"证据编号": m["证据编号"], "材料名称": m["证据名称"], "数量": 1}
                for m in pkg.get("成员", [])
            ]
            receipt = {
                "id": receipt_id,
                "签收单号": receipt_no,
                "柜号": cabinet,
                "故障编号": pkg["故障编号"],
                "包号": pkg["包号"],
                "包版本": pkg.get("版本"),
                "签收人": signer,
                "交单人": pkg.get("打包人"),
                "签收时间": now_str(),
                "签收地点": "综合档案柜台",
                "收到材料": items,
                "签收备注": _as_text(payload.get("note"))
                or f"柜台核对 {pkg['包号']} 材料齐全后签收，写入柜号 {cabinet}；尚未归入正式档案。",
                "签收单已交付查档人": False,
                "交付时间": None,
                "查档人": None,
                "状态": "已签收（原单不可更改）",
                "场景": SCENARIO_TAG,
            }
            receipt["哈希"] = digest(
                {
                    "签收单号": receipt_no,
                    "柜号": cabinet,
                    "故障编号": pkg["故障编号"],
                    "包号": pkg["包号"],
                    "收到材料": items,
                    "签收时间": receipt["签收时间"],
                }
            )
            receipts.append(receipt)
            pkg["柜号"] = cabinet
            pkg["签收时间"] = receipt["签收时间"]
            pkg["签收单号"] = receipt_no
            pkg["状态"] = "已签收待归档"
            warnings = []
            for m in pkg.get("成员", []):
                live = next(
                    (r for r in data[m["来源模块"]] if r.get("id") == m["记录id"]), None
                )
                verdict = self._verdict(m, live)
                if not verdict["有效"]:
                    warnings.append(f"{m['证据编号']} 当前状态「{verdict['状态']}」，归档前须补正")
            self._add_event(
                data, "柜台签收", fault_code=pkg["故障编号"], package_no=pkg["包号"],
                cabinet=cabinet, receipt_no=receipt_no, operator=signer,
                content=f"柜台签收 {pkg['包号']} 并写入柜号 {cabinet}，出具签收单 {receipt_no}。",
            )
            return {
                "ok": True,
                "message": f"已签收并写入柜号 {cabinet}，签收单 {receipt_no}",
                "receipt": receipt,
                "package": self.enrich_package(pkg, data),
                "warnings": warnings,
            }

    def deliver_receipt(self, receipt_ref: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        with store.transaction(*ALL_COLLECTIONS) as data:
            receipt = self._find_receipt(data[RECEIPT_COLLECTION], receipt_ref)
            if receipt is None:
                raise ArchiveError(f"签收单不存在：{receipt_ref}", 404)
            receipt["签收单已交付查档人"] = True
            receipt["交付时间"] = now_str()
            receipt["查档人"] = _as_text(payload.get("requester") or payload.get("查档人")) or "查档人"
            self._add_event(
                data, "交付签收单", fault_code=receipt["故障编号"],
                receipt_no=receipt["签收单号"], cabinet=receipt.get("柜号"),
                operator=receipt.get("签收人"),
                content=f"签收单 {receipt['签收单号']} 已交给 {receipt['查档人']}。",
            )
            return {"ok": True, "message": f"签收单 {receipt['签收单号']} 已交付查档人", "receipt": receipt}

    # ---------- 正式归档 ----------

    def archive_package(self, package_ref: str | int, payload: dict[str, Any]) -> dict[str, Any]:
        scope = _as_text(payload.get("scope")) or "valid-only"
        if scope not in ("all", "valid-only"):
            raise ArchiveError("归档范围 scope 只能是 all（整包）或 valid-only（仅有效材料+同柜补件）", 400)
        archiver = _as_text(payload.get("archiver") or payload.get("归档人")) or "柜台归档员"
        with store.transaction(*ALL_COLLECTIONS) as data:
            pkg = self._find_package(data[PACKAGE_COLLECTION], package_ref)
            if pkg is None:
                raise ArchiveError(f"档案包不存在：{package_ref}", 404)
            if pkg.get("状态") == "已正式归档":
                raise ArchiveError(f"档案包 {pkg['包号']} 已正式归档，不能重复归档", 409)
            if pkg.get("状态") != "已签收待归档":
                raise ArchiveError(
                    f"档案包 {pkg['包号']} 当前状态为「{pkg.get('状态')}」；须先组建、提交并由柜台签收",
                    400,
                )
            filed: list[dict[str, Any]] = []
            supplements: list[dict[str, Any]] = []
            for m in pkg.get("成员", []):
                live = next(
                    (r for r in data[m["来源模块"]] if r.get("id") == m["记录id"]), None
                )
                verdict = self._verdict(m, live)
                if verdict["有效"] and live is not None:
                    filed.append(
                        {
                            "证据编号": m["证据编号"],
                            "证据名称": m["证据名称"],
                            "来源模块": m["来源模块"],
                            "记录id": m["记录id"],
                            "业务编号": m.get("业务编号"),
                            "打包版本": pkg.get("版本"),
                            "来源包号": pkg["包号"],
                            "归档时状态": live.get("status"),
                            "归档快照": copy.deepcopy(live),
                            "快照哈希": digest(live),
                            "补正自": live.get("补正自"),
                        }
                    )
                else:
                    supplements.append(
                        {
                            "证据编号": m["证据编号"],
                            "证据名称": m["证据名称"],
                            "打包时状态": m.get("打包时状态"),
                            "当前状态": verdict["状态"],
                            "原因": verdict["原因"],
                            "处置": "不得作为有效完工证据归入；列同柜补件，向维修工作台下发补件/更正待办，"
                            "补正后以新档案包补办",
                        }
                    )
            if scope == "all" and supplements:
                codes = "、".join(s["证据编号"] for s in supplements)
                raise ArchiveError(
                    f"整包归档被拒绝：{codes} 当前已撤回或无效。M17 撤回后，任何新归档都不能把初版包里的 "
                    "M17 当作有效完工证据。请用新包补办 M17 后整包归档，或选择 valid-only "
                    "先把 M16 单独归档并把 M17 列作同柜补件。",
                    409,
                )
            if not filed:
                raise ArchiveError("包内没有当前有效的证据，无法形成正式档案", 400)

            files = data[FILE_COLLECTION]
            file_id = max((int(f.get("id", 0)) for f in files), default=0) + 1
            seq = len(files) + 1
            cabinet = pkg.get("柜号") or "NOCAB"
            archive_no = f"DA-{pkg['故障编号']}-{cabinet}-{seq:02d}"
            receipt = self._find_receipt(data[RECEIPT_COLLECTION], pkg.get("签收单号") or "")
            comparison = self._build_comparison(receipt, filed, supplements)
            conclusion = (
                f"正式归档 {archive_no}：实际归入 {len(filed)} 份有效证据"
                + (f"；{len(supplements)} 份失效证据列同柜补件（{'、'.join(s['证据编号'] for s in supplements)}）"
                   if supplements else "；包内证据均当前有效")
            )
            fa = {
                "id": file_id,
                "档案号": archive_no,
                "柜号": cabinet,
                "故障编号": pkg["故障编号"],
                "来源包号": pkg["包号"],
                "来源包版本": pkg.get("版本"),
                "关联签收单号": pkg.get("签收单号"),
                "成员": filed,
                "补件清单": supplements,
                "比对": comparison,
                "状态": "已正式归档",
                "归档时间": now_str(),
                "归档人": archiver,
                "归档结论": conclusion,
                "内容哈希": digest(
                    {
                        "档案号": archive_no,
                        "柜号": cabinet,
                        "故障编号": pkg["故障编号"],
                        "成员": [{"证据编号": f["证据编号"], "快照哈希": f["快照哈希"]} for f in filed],
                    }
                ),
                "场景": SCENARIO_TAG,
            }
            files.append(fa)

            pkg["归档档案号"] = archive_no
            pkg["归档时间"] = fa["归档时间"]
            if supplements:
                pkg["状态"] = "部分归档：有效材料已归入，缺件列同柜补件"
                for s in supplements:
                    self._ensure_todo(
                        data,
                        obj_code=s["证据编号"],
                        fault_code=pkg["故障编号"],
                        cabinet=cabinet,
                        kind="补件/更正",
                        reason=s["原因"],
                        source=f"正式归档 {archive_no} 发现缺件",
                    )
            else:
                pkg["状态"] = "已正式归档"

            # 若补正待办对应的补正记录已随本档案归入，办结该待办。
            for todo in data[TODO_COLLECTION]:
                if todo.get("状态") != "待办":
                    continue
                obj = todo.get("对象编号")
                satisfied = any(
                    f.get("证据编号") == obj
                    or f.get("补正自") == obj
                    or f.get("业务编号") == obj
                    for f in filed
                )
                if satisfied:
                    todo["状态"] = "已办结"
                    todo["办结时间"] = now_str()
                    todo["办结结果"] = f"补正材料已随正式档案 {archive_no} 实际归入"

            self._add_event(
                data, "正式归档", fault_code=pkg["故障编号"], package_no=pkg["包号"],
                cabinet=cabinet, archive_no=archive_no, operator=archiver,
                content=conclusion,
            )
            return {
                "ok": True,
                "message": conclusion,
                "file": fa,
                "package": self.enrich_package(pkg, data),
                "comparison": comparison,
            }

    # ---------- 维修工作台待办 ----------

    def dispatch_remedy(self, fault_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        obj_code = _as_text(payload.get("maintenance_code") or payload.get("证据编号") or "M17")
        kind = _as_text(payload.get("kind")) or "补件/更正"
        reason = _as_text(payload.get("reason")) or (
            f"{obj_code} 在初版档案包之后被撤回/状态失效，不能作为有效完工证据，"
            "需向维修工作台下发补件或更正待办，补正后用新包补办"
        )
        with store.transaction(*ALL_COLLECTIONS) as data:
            fault = self._find_fault(data["fault"], fault_code)
            if fault is None:
                raise ArchiveError(f"故障编号 {fault_code} 不存在", 404)
            cabinet = _as_text(payload.get("cabinet"))
            if not cabinet:
                cabinet = next(
                    (p.get("柜号") for p in data[PACKAGE_COLLECTION]
                     if p.get("故障编号") == fault_code and p.get("柜号")),
                    None,
                )
            todo = self._ensure_todo(
                data, obj_code=obj_code, fault_code=fault_code, cabinet=cabinet,
                kind=kind, reason=reason,
                source=_as_text(payload.get("source")) or "查档试调阅/归档办结结果",
            )
            return {"ok": True, "message": f"已向维修工作台下发 {obj_code} {kind}待办 {todo['待办编号']}",
                    "todo": todo}

    def complete_todo(self, todo_ref: str | int, payload: dict[str, Any]) -> dict[str, Any]:
        correction = payload.get("correction") or payload.get("补正") or {}
        if not isinstance(correction, dict):
            correction = {}
        with store.transaction(*ALL_COLLECTIONS) as data:
            todo = self._find_todo(data[TODO_COLLECTION], todo_ref)
            if todo is None:
                raise ArchiveError(f"待办不存在：{todo_ref}", 404)
            if todo.get("状态") != "待办":
                raise ArchiveError(f"待办 {todo.get('待办编号')} 已办结，不能重复办理", 400)
            obj = todo.get("对象编号", "M17")
            maints = data["maintenance"]
            new_id = max((int(m.get("id", 0)) for m in maints), default=0) + 1
            code = _as_text(
                correction.get("code") or correction.get("登记编号") or payload.get("code")
            ) or f"{obj}-R1"
            if self._find_maintenance(maints, code) is not None:
                raise ArchiveError(f"补正记录编号 {code} 已存在，请更换编号", 409)
            record = {
                "id": new_id,
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "维修日期": _as_text(correction.get("维修日期")) or now_str()[:10],
                "维修内容": _as_text(correction.get("维修内容"))
                or f"{obj} 撤回后补正：重新更换闪光控制板并复检合格，提交更正完工记录",
                "更换部件": _as_text(correction.get("更换部件"))
                or "闪光控制板 CTRL-220（复检合格批次 B220-2612）",
                "维修人员": _as_text(correction.get("维修人员")) or "维修员 李辙",
                "登记编号": code,
                "故障编号": todo.get("关联故障编号") or FAULT_CODE,
                "负责人": _as_text(correction.get("负责人")) or "维修班长 郑工",
                "附注": _as_text(correction.get("更正说明"))
                or f"针对 {obj} 撤回的补件/更正记录，供新档案包补办同柜归档。",
                "验收结论": _as_text(correction.get("验收结论")) or "复检通过",
                "补正自": obj,
                "补件类型": "更正补件",
                "场景": SCENARIO_TAG,
            }
            maints.append(record)
            todo["状态"] = "已办结"
            todo["办结时间"] = now_str()
            todo["补正记录编号"] = code
            todo["补正记录id"] = new_id
            todo["办结结果"] = f"维修工作台已提交 {obj} 的补正记录 {code}（maintenance#{new_id}，已确认），可组建新包补办"
            self._add_event(
                data, "办结维修待办", fault_code=record["故障编号"],
                operator=record["维修人员"],
                content=f"待办 {todo['待办编号']} 办结：生成补正维修记录 {code}。",
            )
            return {
                "ok": True,
                "message": f"M17 补件/更正已办结，补正记录 {code} 已确认，可组建新包",
                "todo": todo,
                "maintenance": record,
            }

    # ---------- 场景重置 ----------

    def reset_scenario(self) -> dict[str, Any]:
        opening = build_opening_collections()
        with store.transaction(*ALL_COLLECTIONS) as data:
            # 业务记录：清掉 S11 夹具与流程中产生的 F18 补正记录，再恢复开场四条。
            data["fault"] = [
                r
                for r in data["fault"]
                if r.get("登记编号") not in ("F18", "F19") and r.get("场景") != SCENARIO_TAG
            ]
            data["fault"].extend(copy.deepcopy([F18, F19]))
            data["maintenance"] = [
                r
                for r in data["maintenance"]
                if r.get("故障编号") != FAULT_CODE and r.get("场景") != SCENARIO_TAG
            ]
            data["maintenance"].extend(copy.deepcopy([M16, M17]))
            for name in (
                PACKAGE_COLLECTION,
                RECEIPT_COLLECTION,
                FILE_COLLECTION,
                RETRIEVAL_COLLECTION,
                TODO_COLLECTION,
                EVENT_COLLECTION,
            ):
                data[name] = copy.deepcopy(opening[name])
        return self.state()

    # ---------- 下载产物 ----------

    def package_artifact(self, package_ref: str | int, fmt: str = "zip") -> tuple[bytes, str, str]:
        pkg = self._find_package(store.rows(PACKAGE_COLLECTION), package_ref)
        if pkg is None:
            raise ArchiveError(f"档案包不存在：{package_ref}", 404)
        receipt = self._receipt_for_pkg(store.rows(RECEIPT_COLLECTION), pkg)
        fmt = (fmt or "zip").lower()
        if fmt == "json":
            return art._json_bytes({"package": pkg, "receipt": receipt}), "application/json; charset=utf-8", f"{pkg['包号']}.json"
        if fmt == "md":
            return (
                art.package_markdown(pkg, receipt).encode("utf-8"),
                "text/markdown; charset=utf-8",
                f"{pkg['包号']}.md",
            )
        return (
            art.render_package_zip(pkg, receipt),
            "application/zip",
            f"{pkg['包号']}.zip",
        )

    def file_artifact(self, file_ref: str | int, fmt: str = "zip") -> tuple[bytes, str, str]:
        fa = self._find_file(store.rows(FILE_COLLECTION), file_ref)
        if fa is None:
            raise ArchiveError(f"正式档案文件不存在：{file_ref}", 404)
        receipt = self._find_receipt(store.rows(RECEIPT_COLLECTION), fa.get("关联签收单号") or "")
        # 同故障最早签收单即交给查档人的「原签收」（C18 初版签收单），
        # 用它与本次实际归档版本做跨版本比对，随正式档案 ZIP 一并提供。
        same_fault_receipts = [
            r for r in store.rows(RECEIPT_COLLECTION) if r.get("故障编号") == fa.get("故障编号")
        ]
        original_receipt = (
            sorted(same_fault_receipts, key=lambda r: int(r.get("id", 0)))[0]
            if same_fault_receipts
            else receipt
        )
        cross_comparison = self._build_comparison(
            original_receipt, fa.get("成员", []), fa.get("补件清单", [])
        )
        fmt = (fmt or "zip").lower()
        if fmt == "json":
            return art._json_bytes(
                {"file": fa, "receipt": receipt, "original_receipt": original_receipt,
                 "cross_comparison": cross_comparison}
            ), "application/json; charset=utf-8", f"{fa['档案号']}.json"
        if fmt == "md":
            text = art.formal_markdown(fa, receipt)
            text += "\n" + art.comparison_markdown(cross_comparison)
            return text.encode("utf-8"), "text/markdown; charset=utf-8", f"{fa['档案号']}.md"
        return art.render_file_zip(
            fa, receipt,
            original_receipt=original_receipt,
            cross_comparison=cross_comparison,
        ), "application/zip", f"{fa['档案号']}.zip"

    def receipt_artifact(self, receipt_ref: str, fmt: str = "md") -> tuple[bytes, str, str]:
        receipt = self.get_receipt(receipt_ref)
        fmt = (fmt or "md").lower()
        if fmt == "json":
            return art._json_bytes(receipt), "application/json; charset=utf-8", f"{receipt['签收单号']}.json"
        text = (
            f"# 档案柜台签收单（原单不可更改）\n\n"
            f"- 签收单号：{receipt['签收单号']}\n- 柜号：{receipt['柜号']}\n"
            f"- 故障编号：{receipt['故障编号']}\n- 档案包：{receipt['包号']}（{receipt.get('包版本')}）\n"
            f"- 签收人：{receipt['签收人']}　签收时间：{receipt['签收时间']}\n"
            f"- 交单人：{receipt.get('交单人')}　地点：{receipt.get('签收地点')}\n\n"
            f"## 收到材料\n\n"
            + "\n".join(f"- {i['证据编号']}：{i['材料名称']}（{i['数量']} 份）" for i in receipt["收到材料"])
            + f"\n\n备注：{receipt.get('签收备注')}\n"
            + f"交付查档人：{'是' if receipt.get('签收单已交付查档人') else '否'}"
            + (f"（{receipt.get('查档人')}，{receipt.get('交付时间')}）" if receipt.get("交付时间") else "")
            + f"\n哈希：{receipt.get('哈希','')}\n"
        )
        return text.encode("utf-8"), "text/markdown; charset=utf-8", f"{receipt['签收单号']}.md"

    # ---------- 内部工具 ----------

    def enrich_package(self, pkg: dict[str, Any], data: dict[str, Any] | None = None) -> dict[str, Any]:
        members_out = []
        for m in pkg.get("成员", []):
            live = None
            if data is not None:
                live = next(
                    (r for r in data.get(m["来源模块"], []) if r.get("id") == m["记录id"]),
                    None,
                )
            else:
                live = store.find(m["来源模块"], m["记录id"])
            verdict = self._verdict(m, live)
            members_out.append(
                {
                    **m,
                    "当前状态": verdict["状态"],
                    "当前有效": verdict["有效"],
                    "效力说明": verdict["原因"],
                }
            )
        out = dict(pkg)
        out["成员"] = members_out
        out["有效证据数"] = sum(1 for m in members_out if m["当前有效"])
        out["无效证据数"] = sum(1 for m in members_out if not m["当前有效"])
        return out

    @staticmethod
    def _verdict(member: dict[str, Any], live: dict[str, Any] | None) -> dict[str, Any]:
        if live is None:
            return {"有效": False, "状态": "缺失", "原因": f"{member.get('证据编号')} 源记录不存在"}
        status = str(live.get("status", ""))
        if status == "已确认":
            return {"有效": True, "状态": status, "原因": "记录当前为已确认，可作为有效完工证据"}
        if status == "已撤回":
            withdrawn_at = live.get("撤回时间") or "撤回后"
            return {
                "有效": False,
                "状态": status,
                "原因": f"该记录已于 {withdrawn_at} 被维修员撤回，完工证据暂不成立；"
                "初版包/旧签收单不能使其重新成为有效归档证据",
            }
        return {"有效": False, "状态": status, "原因": f"记录当前状态为「{status}」，非已确认"}

    @staticmethod
    def _make_member(record: dict[str, Any], *, packed_status: str) -> dict[str, Any]:
        snapshot = copy.deepcopy(record)
        return {
            "证据编号": str(record.get("登记编号") or record.get("id")),
            "证据名称": (
                f"{record.get('登记编号')} "
                + str(record.get("维修内容") or record.get("故障现象") or "业务记录")[:40]
            ),
            "来源模块": "maintenance" if "更换部件" in record else "fault",
            "记录id": int(record["id"]),
            "业务编号": record.get("登记编号"),
            "打包时状态": packed_status,
            "快照": snapshot,
            "快照哈希": digest(snapshot),
        }

    @staticmethod
    def _find_in(rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            rid = int(ref)
            hit = next((r for r in rows if r.get("id") == rid), None)
            if hit:
                return hit
        text = str(ref)
        return next(
            (r for r in rows if str(r.get("登记编号")) == text or str(r.get("故障编号")) == text),
            None,
        )

    def _find_fault(self, rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        return self._find_in(rows, ref)

    def _find_maintenance(self, rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        return self._find_in(rows, ref)

    @staticmethod
    def _find_maintenance_by_code(
        rows: list[dict[str, Any]], ref: str | int
    ) -> dict[str, Any] | None:
        """按维修记录自身编号（登记编号或数字 id）查找，不匹配关联的故障编号。"""
        if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
            hit = next((r for r in rows if r.get("id") == int(ref)), None)
            if hit:
                return hit
        text = str(ref)
        return next((r for r in rows if str(r.get("登记编号")) == text), None)

    @staticmethod
    def _find_package(rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            hit = next((p for p in rows if p.get("id") == int(ref)), None)
            if hit:
                return hit
        return next((p for p in rows if p.get("包号") == str(ref)), None)

    @staticmethod
    def _find_receipt(rows: list[dict[str, Any]], ref: str) -> dict[str, Any] | None:
        if not ref:
            return None
        return next(
            (r for r in rows if r.get("签收单号") == ref or r.get("id") == ref),
            None,
        )

    @staticmethod
    def _find_file(rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
            hit = next((f for f in rows if f.get("id") == int(ref)), None)
            if hit:
                return hit
        return next((f for f in rows if f.get("档案号") == str(ref)), None)

    @staticmethod
    def _find_todo(rows: list[dict[str, Any]], ref: str | int) -> dict[str, Any] | None:
        if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
            hit = next((t for t in rows if t.get("id") == int(ref)), None)
            if hit:
                return hit
        return next((t for t in rows if t.get("待办编号") == str(ref)), None)

    @staticmethod
    def _choose_package(pkgs: list[dict[str, Any]], evidence: str | None) -> dict[str, Any] | None:
        if not pkgs:
            return None
        if evidence:
            with_ev = [p for p in pkgs if any(m.get("证据编号") == evidence for m in p.get("成员", []))]
            if with_ev:
                return sorted(with_ev, key=lambda p: int(p.get("版本号", 0)))[-1]
        return sorted(pkgs, key=lambda p: int(p.get("版本号", 0)))[-1]

    @staticmethod
    def _receipt_for_pkg(receipts: list[dict[str, Any]], pkg: dict[str, Any]) -> dict[str, Any] | None:
        no = pkg.get("签收单号")
        hit = next((r for r in receipts if r.get("签收单号") == no), None) if no else None
        if hit:
            return hit
        return next((r for r in receipts if r.get("包号") == pkg.get("包号")), None)

    @staticmethod
    def _latest_file(
        files: list[dict[str, Any]], *, cabinet: str | None, fault: str | None
    ) -> dict[str, Any] | None:
        pool = files
        if cabinet:
            pool = [f for f in pool if f.get("柜号") == cabinet]
        if fault:
            pool = [f for f in pool if f.get("故障编号") == fault]
        if not pool:
            return None
        return sorted(pool, key=lambda f: int(f.get("id", 0)))[-1]

    def _ensure_todo(
        self,
        data: dict[str, Any],
        *,
        obj_code: str,
        fault_code: str,
        cabinet: str | None,
        kind: str,
        reason: str,
        source: str,
    ) -> dict[str, Any]:
        todos = data[TODO_COLLECTION]
        existing = next(
            (
                t
                for t in todos
                if t.get("对象编号") == obj_code and t.get("状态") == "待办"
            ),
            None,
        )
        if existing is not None:
            return existing
        todo_id = max((int(t.get("id", 0)) for t in todos), default=0) + 1
        todo = {
            "id": todo_id,
            "待办编号": f"TODO-{todo_id:03d}",
            "工作台": "维修工作台",
            "类型": kind,
            "对象编号": obj_code,
            "关联故障编号": fault_code,
            "柜号": cabinet,
            "标题": f"{obj_code} 补件/更正待办",
            "原因": reason,
            "来源": source,
            "状态": "待办",
            "下发时间": now_str(),
            "下发人": "档案柜台",
            "办结时间": None,
            "办结结果": None,
            "场景": SCENARIO_TAG,
        }
        todos.append(todo)
        self._add_event(
            data, "下发维修待办", fault_code=fault_code, cabinet=cabinet,
            operator="档案柜台",
            content=f"按归档办结结果向维修工作台下发 {obj_code}「{kind}」待办 {todo['待办编号']}。",
        )
        return todo

    @staticmethod
    def _add_event(
        data: dict[str, Any],
        event_type: str,
        *,
        fault_code: str = "",
        package_no: str = "",
        cabinet: str | None = None,
        receipt_no: str = "",
        archive_no: str = "",
        operator: str = "",
        content: str = "",
    ) -> dict[str, Any]:
        events = data[EVENT_COLLECTION]
        event = {
            "id": max((int(e.get("id", 0)) for e in events), default=0) + 1,
            "时间": now_str(),
            "类型": event_type,
            "故障编号": fault_code,
            "包号": package_no,
            "柜号": cabinet,
            "签收单号": receipt_no,
            "档案号": archive_no,
            "操作人": operator,
            "内容": content,
        }
        events.append(event)
        return event

    def _log_retrieval(
        self,
        *,
        cabinet: str | None,
        fault: str,
        evidence: str | None,
        mode: str,
        result: str,
        operator: str,
    ) -> None:
        try:
            with store.edit(RETRIEVAL_COLLECTION) as rows:
                rows.append(
                    {
                        "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
                        "时间": now_str(),
                        "柜号": cabinet,
                        "故障编号": fault,
                        "证据编号": evidence,
                        "调阅模式": mode,
                        "结果": result,
                        "调阅人": operator,
                    }
                )
        except Exception:
            # 审计日志失败不应阻断调阅本身；主数据事务仍由各业务动作保证。
            pass

    @staticmethod
    def _build_comparison(
        receipt: dict[str, Any] | None,
        filed: list[dict[str, Any]],
        supplements: list[dict[str, Any]],
    ) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        filed_by_code = {f.get("证据编号"): f for f in filed}
        receipt_items = (receipt or {}).get("收到材料", [])
        for item in receipt_items:
            code = item.get("证据编号")
            name = item.get("材料名称", "")
            f = filed_by_code.get(code)
            if f is not None:
                rows.append(
                    {
                        "原签收项": f"{code} {name}",
                        "签收时版本": f"{(receipt or {}).get('包号')} 打包时点快照（{item.get('数量', 1)} 份）",
                        "实际归档": f"{code}（{f.get('来源模块')}#{f.get('记录id')}，归档时状态 {f.get('归档时状态')}）",
                        "结论": "一致：原签收的该证据按当前有效版本实际归入正式档案",
                    }
                )
                continue
            replacement = next((f for f in filed if f.get("补正自") == code), None)
            sup = next((s for s in supplements if s.get("证据编号") == code), None)
            if replacement is not None:
                rows.append(
                    {
                        "原签收项": f"{code} {name}",
                        "签收时版本": "初版包打包时点（该记录当时已确认）",
                        "实际归档": f"原 {code} 撤回未归入；同柜补入更正记录 {replacement.get('证据编号')}"
                        f"（{replacement.get('归档时状态')}，补正自 {code}）",
                        "结论": "差异已补正：初版 M17 因撤回不得作为有效证据，新包补办的更正记录同柜归入",
                    }
                )
            else:
                reason = (sup or {}).get("原因") or "当前无有效版本"
                rows.append(
                    {
                        "原签收项": f"{code} {name}",
                        "签收时版本": "初版包打包时点（该记录当时已确认）",
                        "实际归档": "未归入，列同柜补件",
                        "结论": f"差异：{reason}",
                    }
                )
        receipt_codes = {i.get("证据编号") for i in receipt_items}
        for f in filed:
            if f.get("证据编号") not in receipt_codes:
                rows.append(
                    {
                        "原签收项": "（原签收单未列此项）",
                        "签收时版本": "—",
                        "实际归档": f"{f.get('证据编号')} 补正记录（补正自 {f.get('补正自', '—')}，"
                        f"{f.get('归档时状态')}）",
                        "结论": "新增同柜补件，随新档案包正式归入",
                    }
                )
        m17_diff = any("M17" in r["原签收项"] and "差异" in r["结论"] for r in rows)
        conclusion = (
            "原签收与柜号 C18 始终可查，只证明柜台曾收到初版材料；实际归档以归档时点的有效记录为准："
            "M16 独立验收通过并归入，初版包内 M17 因撤回被排除，由维修工作台补正后的新记录随新包同柜归入。"
            if m17_diff
            else "原签收材料与实际归档版本一致。"
        )
        return {"rows": rows, "结论": conclusion}


archive_service = ArchiveService()
