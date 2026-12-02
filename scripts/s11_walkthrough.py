#!/usr/bin/env python3
"""S11 联合归档端到端验收 walkthrough（仅用标准库）。

按任务书给定的办理顺序执行并断言：

  0. 重置为开场状态（F18/F19 同描述、M16 已确认、M17 已撤回、C18 初版包已签收）
  1. 按 C18 试办调阅 M16 —— 独立通过材料可即时提供；M17 被旧签收单线索阻止
  2. F19（描述相同）按故障编号隔离，拿不到 F18 任何材料；跨柜号+故障请求被拒
  3. 下载初版包与原签收，冻结内容与哈希留档
  4. 向维修工作台下发 M17 补件/更正待办并办结，生成补正记录 M17-R1
  5. 用新包 ARC-F18-V2 补办（F18+M16+M17-R1）→ 提交 → 柜台签收 C18
  6. 拒绝把含撤回 M17 的初版包整包归档；新包正式归档，生成正式档案文件
  7. 正式调阅 + 原签收/实际归档比对
  8. 再次下载初版包与原签收，逐字节/哈希证明补证未覆盖它们
  9. 另跑「M16 单独归档 + M17 同柜补件」分支，最后重置回开场状态

用法：
  python3 scripts/s11_walkthrough.py [--base-url http://127.0.0.1:8000] [--out /tmp/s11-out]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

PASS = 0
FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS
    if condition:
        PASS += 1
        print(f"  ✅ {name}" + (f" — {detail}" if detail else ""))
    else:
        FAILURES.append(f"{name} {detail}")
        print(f"  ❌ {name} — {detail}")


class Client:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")

    def request(self, method: str, path: str, body=None, raw: bool = False):
        # 保留 URL 结构字符，仅把中文等非 ASCII 查询内容百分号编码。
        path = urllib.parse.quote(path, safe=":/?&=%")
        url = self.base + path
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                content = resp.read()
                status = resp.status
                ctype = resp.headers.get("Content-Type", "")
                cd = resp.headers.get("Content-Disposition", "")
        except urllib.error.HTTPError as exc:
            content = exc.read()
            status = exc.code
            ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
            cd = exc.headers.get("Content-Disposition", "") if exc.headers else ""
        if raw or "zip" in ctype or "markdown" in ctype or "octet-stream" in ctype:
            return status, content, ctype, cd
        try:
            return status, json.loads(content.decode("utf-8")), ctype, cd
        except Exception:
            return status, content.decode("utf-8", "replace"), ctype, cd

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body=body or {}, **kw)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wait_health(client: Client, tries: int = 30) -> None:
    for _ in range(tries):
        try:
            status, payload, _, _ = client.get("/api/health")
            if status == 200 and isinstance(payload, dict) and payload.get("ok"):
                print(f"后端就绪：{payload}")
                return
        except Exception:
            pass
        time.sleep(1)
    raise SystemExit("后端未就绪，请先启动 backend（./run.sh 或 uvicorn app.main:app --port 8000）")


def extract_zip_manifest(zip_bytes: bytes) -> dict:
    import io

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        return json.loads(zf.read("档案包清单.json").decode("utf-8")), zf.namelist()


def run_prescribed_path(c: Client, out: Path) -> None:
    print("\n=== 0. 重置开场场景 ===")
    status, state, _, _ = c.post("/api/archive/scenario/reset")
    check("重置场景返回 200", status == 200, f"status={status}")
    check("开场仅 1 个档案包 V1", len(state["packages"]) == 1, f"packages={[p['包号'] for p in state['packages']]}")
    check("开场无正式档案", state["files"] == [])
    check("开场无待办", state["todos"] == [])

    print("\n=== 1. 开场数据与故障编号隔离 ===")
    status, f18, _, _ = c.get("/api/fault/18")
    status19, f19, _, _ = c.get("/api/fault/19")
    check("F18/F19 业务记录存在且 id=18/19", status == 200 and status19 == 200,
          f"status={status}/{status19} codes={f18.get('登记编号') if isinstance(f18, dict) else f18},"
          f"{f19.get('登记编号') if isinstance(f19, dict) else f19}")
    check("F18 与 F19 故障现象描述完全相同",
          isinstance(f18, dict) and isinstance(f19, dict) and f18.get("故障现象") == f19.get("故障现象"),
          str(f18.get("故障现象") if isinstance(f18, dict) else f18))

    status, dossier18, _, _ = c.get("/api/archive/faults/F18/dossier")
    check("F18 档案卷宗可查", status == 200 and dossier18["cabinet"] == "C18",
          f"cabinet={dossier18.get('cabinet')}")
    status, f19_dossier, _, _ = c.get("/api/archive/faults/F19/dossier")
    check("F19 无任何档案材料（404）", status == 404 and "F19" in f19_dossier.get("detail", ""),
          str(f19_dossier)[:100])

    status, cross, _, _ = c.get("/api/archive/retrieve?cabinet=C18&fault=F19&evidence=M16")
    check("C18+F19 交叉请求被拒（403）", status == 403, str(cross)[:120])
    status, f19_ret, _, _ = c.get("/api/archive/retrieve?fault=F19&evidence=M16")
    check("按 F19 调阅返回 404 且不返回任何 F18 数据",
          status == 404 and "F19" in f19_ret.get("detail", "")
          and "ARC-F18" not in str(f19_ret) and "C18" not in str(f19_ret),
          str(f19_ret)[:120])

    print("\n=== 2. 按 C18 试办调阅 M16 / M17 ===")
    status, trial16, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M16&mode=trial")
    check("试调阅 C18/M16 返回 200", status == 200)
    check("M16 准予提供（admitted=true）", trial16.get("admitted") is True)
    m16 = trial16["materials"][0]["材料记录"] if trial16.get("materials") else {}
    check("提供的 M16 是独立验收通过的完工更换记录",
          m16.get("登记编号") == "M16" and m16.get("status") == "已确认"
          and m16.get("验收结论") == "独立验收通过",
          f"status={m16.get('status')} 验收={m16.get('验收结论')}")
    check("试调阅同时明示 M17 已撤回、旧签收不等于归档",
          any("M17" in w and "撤回" in w for w in trial16.get("warnings", [])),
          trial16["warnings"][0][:80] if trial16.get("warnings") else "")

    status, trial17, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M17&mode=trial")
    check("试调阅 C18/M17 被阻止（admitted=false）", status == 200 and trial17.get("admitted") is False)
    check("阻止原因引用撤回事实",
          bool(trial17.get("blocked")) and "撤回" in trial17["blocked"][0]["效力说明"],
          trial17.get("blocked", [{}])[0].get("效力说明", "")[:80])

    status, formal_before, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M16&mode=formal")
    check("归档前正式调阅返回 409 并引导试办", status == 409 and "试办" in formal_before.get("detail", ""),
          str(formal_before)[:120])

    print("\n=== 3. 下载初版包与原签收（留档哈希） ===")
    out.mkdir(parents=True, exist_ok=True)
    status, v1_zip, ctype, cd = c.get("/api/archive/packages/ARC-F18-V1/download?fmt=zip", raw=True)
    check("下载初版包 ZIP 200", status == 200 and ctype == "application/zip", f"{status} {ctype}")
    (out / "初版包_ARC-F18-V1.zip").write_bytes(v1_zip)
    v1_manifest, v1_names = extract_zip_manifest(v1_zip)
    check("初版 ZIP 含清单/说明/三份证据快照/原签收",
          {"档案包清单.json", "档案包说明.md", "证据_F18_fault.json",
           "证据_M16_maintenance.json", "证据_M17_maintenance.json", "原签收单.json"} <= set(v1_names),
          str(v1_names))
    v1_m17_frozen = json.loads(zipfile.ZipFile(__import__("io").BytesIO(v1_zip)).read("证据_M17_maintenance.json"))
    check("初版包内 M17 冻结为打包时点「已确认」且无撤回字段",
          v1_m17_frozen["status"] == "已确认" and not v1_m17_frozen.get("撤回原因"),
          f"status={v1_m17_frozen['status']}")
    v1_manifest_hash = sha256(json.dumps(v1_manifest, ensure_ascii=False, sort_keys=True).encode())
    v1_zip_hash = sha256(v1_zip)

    status, v1_json, _, _ = c.get("/api/archive/packages/ARC-F18-V1/download?fmt=json")
    v1_json_bytes = json.dumps(v1_json, ensure_ascii=False, sort_keys=True).encode()
    (out / "初版包_ARC-F18-V1.json").write_bytes(v1_json_bytes)
    v1_json_hash = sha256(v1_json_bytes)
    check("初版 JSON 中包哈希与状态", v1_json["package"]["内容哈希"] == v1_manifest["档案包"]["内容哈希"])

    status, receipt_raw, _, _ = c.get("/api/archive/receipts/RCP-C18-20261124-01")
    receipt_bytes = json.dumps(receipt_raw, ensure_ascii=False, sort_keys=True).encode()
    (out / "原签收单_RCP-C18-20261124-01.json").write_bytes(receipt_bytes)
    receipt_hash = sha256(receipt_bytes)
    check("原签收单含柜号 C18 与三项材料",
          receipt_raw["柜号"] == "C18" and {i["证据编号"] for i in receipt_raw["收到材料"]} == {"F18", "M16", "M17"})

    status, receipt_md, _, _ = c.get("/api/archive/receipts/RCP-C18-20261124-01/download?fmt=md", raw=True)
    (out / "原签收单_RCP-C18-20261124-01.md").write_bytes(receipt_md)
    receipt_md_hash = sha256(receipt_md)

    print("\n=== 4. 下发并办结 M17 补件/更正待办（维修工作台） ===")
    status, todo_resp, _, _ = c.post("/api/archive/faults/F18/remedy", {
        "maintenance_code": "M17", "kind": "补件/更正",
        "reason": "M17 已被维修员撤回，初版包内 M17 不能作为有效完工证据",
    })
    check("下发 M17 待办 200", status == 200 and todo_resp["todo"]["对象编号"] == "M17",
          todo_resp.get("message", ""))
    todo = todo_resp["todo"]
    check("待办进入维修工作台且状态待办", todo["工作台"] == "维修工作台" and todo["状态"] == "待办",
          todo["待办编号"])
    status, todo_list, _, _ = c.get("/api/archive/todos?status=待办")
    check("待办列表可查", any(t["id"] == todo["id"] for t in todo_list["items"]))

    correction = {
        "code": "M17-R1",
        "维修内容": "M17 撤回后补正：重新更换闪光控制板并经批次复检合格，复测闪光频率正常，提交更正完工记录",
        "更换部件": "闪光控制板 CTRL-220（复检合格批次 B220-2612）",
        "维修人员": "维修员 李辙",
        "更正说明": "原 CTRL-220 批次 B220-2611 复检不合格已撤回；更换合格批次 B220-2612 并复测通过。",
        "验收结论": "复检通过",
    }
    status, done, _, _ = c.post(f"/api/archive/todos/{todo['id']}/complete", {"correction": correction})
    check("办结待办 200", status == 200 and done["todo"]["状态"] == "已办结", done.get("message", ""))
    supp = done["maintenance"]
    check("生成补正记录 M17-R1（已确认、关联 F18、补正自 M17）",
          supp["登记编号"] == "M17-R1" and supp["status"] == "已确认"
          and supp["故障编号"] == "F18" and supp["补正自"] == "M17",
          f"id={supp['id']}")
    status, m17live, _, _ = c.get("/api/maintenance/17")
    check("原 M17 记录仍保留「已撤回」（补证不覆盖原记录）", m17live["status"] == "已撤回" and m17live.get("撤回时间"))

    print("\n=== 5. 用新包补办 M17 并交柜台签收 C18 ===")
    status, v2resp, _, _ = c.post("/api/archive/packages", {
        "fault": "F18",
        "member_codes": ["F18", "M16", "M17-R1"],
        "label": "补正包（新包补办 M17）",
        "note": "M17 撤回后，以维修工作台补正记录 M17-R1 与仍有效的 M16、F18 组建新包",
    })
    check("组建新包 V2 200", status == 200 and v2resp["package"]["包号"] == "ARC-F18-V2",
          v2resp.get("message", str(v2resp)[:160]))
    v2 = v2resp["package"]
    check("V2 成员为 F18/M16/M17-R1 且全部当前有效",
          [m["证据编号"] for m in v2["成员"]] == ["F18", "M16", "M17-R1"]
          and v2["无效证据数"] == 0,
          str([(m["证据编号"], m["当前有效"]) for m in v2["成员"]]))

    status, sub, _, _ = c.post("/api/archive/packages/ARC-F18-V2/submit", {})
    check("V2 提交柜台", status == 200 and sub["package"]["状态"] == "已提交柜台")
    status, sign, _, _ = c.post("/api/archive/packages/ARC-F18-V2/sign", {
        "cabinet": "C18", "signer": "档案柜台 陈柜",
    })
    check("V2 柜台签收并写入同一柜号 C18",
          status == 200 and sign["receipt"]["柜号"] == "C18" and sign["package"]["状态"] == "已签收待归档",
          sign.get("message", str(sign)[:160]))
    check("V2 签收无失效成员警告", sign.get("warnings") == [], str(sign.get("warnings")))
    v2_receipt_no = sign["receipt"]["签收单号"]

    print("\n=== 6. 归档规则与正式归档 ===")
    status, reject_all, _, _ = c.post("/api/archive/packages/ARC-F18-V1/archive", {"scope": "all"})
    check("初版 V1 整包归档被拒绝（含撤回 M17）", status == 409 and "M17" in reject_all.get("detail", ""),
          str(reject_all)[:160])
    status, v1after, _, _ = c.get("/api/archive/packages/ARC-F18-V1")
    check("被拒绝的归档未改变 V1 状态（仍已签收待归档）", v1after["状态"] == "已签收待归档", v1after["状态"])

    status, arch, _, _ = c.post("/api/archive/packages/ARC-F18-V2/archive", {
        "scope": "all", "archiver": "柜台归档员 顾档",
    })
    check("V2 正式归档 200", status == 200 and arch["file"]["状态"] == "已正式归档",
          arch.get("message", str(arch)[:160]))
    fa = arch["file"]
    check("正式档案号按 F18/C18 生成", fa["档案号"].startswith("DA-F18-C18-"), fa["档案号"])
    filed_codes = [m["证据编号"] for m in fa["成员"]]
    check("实际归入版本 = F18 + M16 + M17-R1（不含撤回的原 M17）",
          filed_codes == ["F18", "M16", "M17-R1"], str(filed_codes))
    check("正式档案补件清单为空（新包证据均有效）", fa["补件清单"] == [])
    check("V2 包状态变为已正式归档", arch["package"]["状态"] == "已正式归档")

    print("\n=== 7. 正式调阅与签收/归档比对 ===")
    status, formal16, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M16&mode=formal")
    check("正式调阅 C18/M16 命中实际归档版本",
          status == 200 and formal16["admitted"] and formal16["archive_file"]["档案号"] == fa["档案号"],
          formal16.get("message", ""))
    status, formal17, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M17&mode=formal")
    check("正式调阅 M17 时返回同柜补正记录 M17-R1（标注补正自 M17）",
          status == 200 and formal17["admitted"]
          and any(m["证据编号"] == "M17-R1" and m.get("补正自") == "M17" for m in formal17["materials"]),
          str([(m["证据编号"], m.get("补正自")) for m in formal17.get("materials", [])]))

    # 任务要求的比对：交给查档人的「原签收单」(V1) vs 新包产生的「实际归档版本」(V2 档案)。
    status, cmp, _, _ = c.get(
        f"/api/archive/compare?receipt_no=RCP-C18-20261124-01&file_ref={fa['id']}"
    )
    check("原签收单 × 正式档案 比对接口 200", status == 200)
    rows = cmp["comparison"]["rows"]
    m16_row = next((r for r in rows if r["原签收项"].startswith("M16")), None)
    m17_row = next((r for r in rows if r["原签收项"].startswith("M17 ")), None)
    check("M16 原签收与实际归档一致", bool(m16_row and "一致" in m16_row["结论"]), str(m16_row))
    check("M17 比对明确差异：撤回排除、M17-R1 同柜补入",
          bool(m17_row and "差异" in m17_row["结论"] and "M17-R1" in m17_row["实际归档"]),
          str(m17_row))
    check("比对结论点明原签收只证明收到、归档以有效版本为准", "撤回" in cmp["comparison"]["结论"])

    status, cmp_default, _, _ = c.get("/api/archive/compare?cabinet=C18")
    check("按柜号默认比对取最早原签收单 + 最新正式档案",
          status == 200 and cmp_default["receipt"]["签收单号"] == "RCP-C18-20261124-01"
          and cmp_default["file"]["id"] == fa["id"],
          f"{cmp_default.get('receipt', {}).get('签收单号')} / {cmp_default.get('file', {}).get('档案号')}")

    status, fa_zip, ctype, _ = c.get(f"/api/archive/files/{fa['id']}/download?fmt=zip", raw=True)
    (out / f"正式档案文件_{fa['档案号']}.zip").write_bytes(fa_zip)
    check("下载正式档案 ZIP 200", status == 200 and ctype == "application/zip", f"{status} {ctype}")
    with zipfile.ZipFile(__import__("io").BytesIO(fa_zip)) as zf:
        fa_manifest = json.loads(zf.read("正式档案清单.json").decode("utf-8"))
        fa_md = zf.read("正式档案说明.md").decode("utf-8")
        fa_names = zf.namelist()
        cross_md = zf.read("原签收与实际归档比对.md").decode("utf-8") if "原签收与实际归档比对.md" in fa_names else ""
        orig_receipt_in_zip = [n for n in fa_names if n.startswith("原始签收单_RCP-C18-20261124-01")]
    check("正式 ZIP 含清单/说明/归入证据/来源签收/原始签收/跨版本比对",
          "正式档案清单.json" in fa_names and "正式档案说明.md" in fa_names
          and "来源签收单.json" in fa_names and bool(orig_receipt_in_zip)
          and "原签收与实际归档比对.md" in fa_names
          and "原签收与实际归档版本比对" in fa_md,
          str(fa_names))
    check("正式 ZIP 内跨版本比对写明 M17 撤回排除、M17-R1 同柜补入",
          "M17-R1" in cross_md and "差异" in cross_md and "撤回" in cross_md,
          cross_md[:160].replace("\n", " "))
    check("正式档案清单成员与归档结果一致",
          [m["证据编号"] for m in fa_manifest["成员"]] == ["F18", "M16", "M17-R1"])

    print("\n=== 8. 补证后原包/原签收/柜号仍可查且未被覆盖 ===")
    status, v1_zip2, _, _ = c.get("/api/archive/packages/ARC-F18-V1/download?fmt=zip", raw=True)
    v1_manifest2, _ = extract_zip_manifest(v1_zip2)
    check("重下初版 ZIP 的清单内容与首次逐字一致",
          json.dumps(v1_manifest2, ensure_ascii=False, sort_keys=True)
          == json.dumps(v1_manifest, ensure_ascii=False, sort_keys=True))
    status, v1_json2, _, _ = c.get("/api/archive/packages/ARC-F18-V1/download?fmt=json")
    v1_json_hash2 = sha256(json.dumps(v1_json2, ensure_ascii=False, sort_keys=True).encode())
    check("初版包 JSON 哈希补证前后不变", v1_json_hash2 == v1_json_hash, f"{v1_json_hash} vs {v1_json_hash2}")
    status, receipt2, _, _ = c.get("/api/archive/receipts/RCP-C18-20261124-01")
    receipt_hash2 = sha256(json.dumps(receipt2, ensure_ascii=False, sort_keys=True).encode())
    check("原签收单 JSON 哈希不变（未被补证覆盖）", receipt_hash2 == receipt_hash)
    status, receipt_md2, _, _ = c.get("/api/archive/receipts/RCP-C18-20261124-01/download?fmt=md", raw=True)
    check("原签收单 Markdown 哈希不变", sha256(receipt_md2) == receipt_md_hash)
    status, cab, _, _ = c.get("/api/archive/cabinets/C18")
    check("柜号 C18 始终可查且关联 F18、含两次签收与正式档案",
          status == 200 and cab["fault"] == "F18" and len(cab["receipts"]) == 2
          and len(cab["files"]) == 1,
          f"receipts={len(cab.get('receipts', []))} files={len(cab.get('files', []))}")
    status, f19_dossier2, _, _ = c.get("/api/archive/faults/F19/dossier")
    check("流程结束后 F19 仍取不到 F18 材料", status == 404)

    print("\n=== 9. 下载产物已落盘 ===")
    for p in sorted(out.iterdir()):
        print(f"  · {p.name} ({p.stat().st_size} bytes)")


def run_partial_path(c: Client, out: Path) -> None:
    print("\n=== 分支 B：先单独归档 M16，M17 列同柜补件 ===")
    c.post("/api/archive/scenario/reset")
    status, arch, _, _ = c.post("/api/archive/packages/ARC-F18-V1/archive", {"scope": "valid-only"})
    check("V1 按 valid-only 归档 200", status == 200, arch.get("message", str(arch)[:160]) if isinstance(arch, dict) else str(arch))
    if status != 200:
        return
    fa = arch["file"]
    check("部分归档实际归入 F18+M16（M17 排除）",
          [m["证据编号"] for m in fa["成员"]] == ["F18", "M16"],
          str([m["证据编号"] for m in fa["成员"]]))
    check("M17 列入同柜补件清单并写明撤回原因",
          len(fa["补件清单"]) == 1 and fa["补件清单"][0]["证据编号"] == "M17"
          and "撤回" in fa["补件清单"][0]["原因"])
    check("V1 状态为部分归档", "部分归档" in arch["package"]["状态"], arch["package"]["状态"])
    status, todos, _, _ = c.get("/api/archive/todos?status=待办")
    m17_todos = [t for t in todos["items"] if t["对象编号"] == "M17"]
    check("归档缺件自动向维修工作台下发 M17 补件待办", len(m17_todos) == 1,
          str([(t["待办编号"], t["状态"]) for t in todos["items"]]))
    status, formal_m16, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M16&mode=formal")
    check("部分归档后可正式调阅 M16", status == 200 and formal_m16["admitted"])
    status, formal_m17, _, _ = c.get("/api/archive/retrieve?cabinet=C18&evidence=M17&mode=formal")
    check("部分归档后正式调阅原 M17 被阻止并指向补件",
          status == 200 and formal_m17["admitted"] is False and "补件" in str(formal_m17.get("blocked")))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default="/tmp/s11-out")
    parser.add_argument("--keep-state", action="store_true", help="结束后不重置开场场景")
    args = parser.parse_args()

    c = Client(args.base_url)
    wait_health(c)
    out = Path(args.out)

    try:
        run_prescribed_path(c, out)
        run_partial_path(c, out)
    finally:
        if not args.keep_state:
            print("\n=== 收尾：重置回任务书开场状态，供验收方重新试办 ===")
            status, state, _, _ = c.post("/api/archive/scenario/reset")
            print(f"reset status={status} packages={[p['包号'] for p in state.get('packages', [])]} "
                  f"files={len(state.get('files', []))} todos={len(state.get('todos', []))}")

    print(f"\n{'='*60}\n断言通过 {PASS} 项，失败 {len(FAILURES)} 项")
    if FAILURES:
        for f in FAILURES:
            print("FAIL:", f)
        return 1
    print("🎉 S11 联合归档 walkthrough 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
