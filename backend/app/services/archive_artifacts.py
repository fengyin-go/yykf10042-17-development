"""档案包与正式档案文件的可下载产物渲染（ZIP / JSON / Markdown）。

初版包文件始终由包内**冻结快照**渲染，不读取当前业务记录，
因此 M17 撤回、补正等后续变化不会改写已导出的原包内容。
"""
from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from app.scenario import canonical, digest


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _member_lines(members: list[dict[str, Any]]) -> list[str]:
    lines = []
    for m in members:
        snap = m.get("快照", {})
        lines.append(
            f"- {m.get('证据编号')}｜{m.get('证据名称')}｜"
            f"来源 {m.get('来源模块')}#{m.get('记录id')}｜"
            f"打包时状态：{m.get('打包时状态')}｜快照哈希：{m.get('快照哈希', '')[:16]}"
        )
        if snap:
            for key in ("故障时间", "故障现象", "维修日期", "维修内容", "更换部件", "维修人员", "验收结论"):
                if snap.get(key):
                    lines.append(f"  - {key}：{snap.get(key)}")
    return lines


def package_markdown(pkg: dict[str, Any], *, receipt: dict[str, Any] | None = None) -> str:
    lines = [
        f"# 故障维修档案包（{pkg.get('版本')}）",
        "",
        f"- 包号：{pkg.get('包号')}",
        f"- 故障编号：{pkg.get('故障编号')}",
        f"- 柜号：{pkg.get('柜号') or '（柜台签收时写入）'}",
        f"- 状态：{pkg.get('状态')}",
        f"- 打包人：{pkg.get('打包人')}　打包时间：{pkg.get('打包时间')}",
        f"- 内容哈希：{pkg.get('内容哈希', '')}",
        "",
        "## 包内证据（按打包时点冻结）",
        "",
        *_member_lines(pkg.get("成员", [])),
        "",
        f"## 说明\n\n{pkg.get('说明', '')}",
    ]
    if receipt:
        lines += [
            "",
            "## 对应原签收单",
            "",
            f"- 签收单号：{receipt.get('签收单号')}",
            f"- 柜号：{receipt.get('柜号')}　签收时间：{receipt.get('签收时间')}",
            f"- 签收人：{receipt.get('签收人')}",
            f"- 签收备注：{receipt.get('签收备注')}",
        ]
    return "\n".join(lines) + "\n"


def formal_markdown(file: dict[str, Any], *, receipt: dict[str, Any] | None = None) -> str:
    lines = [
        "# 正式档案文件（实际归入版本）",
        "",
        f"- 档案号：{file.get('档案号')}",
        f"- 柜号：{file.get('柜号')}",
        f"- 故障编号：{file.get('故障编号')}",
        f"- 来源档案包：{file.get('来源包号')}",
        f"- 关联原签收单：{file.get('关联签收单号')}",
        f"- 归档时间：{file.get('归档时间')}　归档人：{file.get('归档人')}",
        f"- 归档结论：{file.get('归档结论')}",
        f"- 内容哈希：{file.get('内容哈希', '')}",
        "",
        "## 实际归入的有效证据",
        "",
    ]
    if file.get("成员"):
        for m in file["成员"]:
            snap = m.get("归档快照", m.get("快照", {}))
            lines.append(
                f"- {m.get('证据编号')}｜{m.get('证据名称')}｜"
                f"记录 {m.get('来源模块')}#{m.get('记录id')}｜归档时状态：{m.get('归档时状态')}"
            )
            for key in ("故障现象", "维修内容", "更换部件", "维修人员", "验收结论", "更正说明"):
                if snap.get(key):
                    lines.append(f"  - {key}：{snap.get(key)}")
    else:
        lines.append("- （无）")
    supplements = file.get("补件清单") or []
    if supplements:
        lines += ["", "## 同柜补件 / 缺件清单", ""]
        for item in supplements:
            lines.append(
                f"- {item.get('证据编号')}：{item.get('原因')}　处置：{item.get('处置')}"
            )
    comparison = file.get("比对")
    if comparison:
        lines += ["", "## 原签收与实际归档版本比对", ""]
        for row in comparison.get("rows", []):
            lines.append(
                f"- {row.get('原签收项')} → {row.get('实际归档')}：{row.get('结论')}"
            )
        if comparison.get("结论"):
            lines += ["", f"**比对结论**：{comparison['结论']}"]
    if receipt:
        lines += [
            "",
            "## 原签收单（存档备查）",
            "",
            f"- {receipt.get('签收单号')}｜柜号 {receipt.get('柜号')}｜"
            f"{receipt.get('签收人')}｜{receipt.get('签收时间')}",
        ]
    return "\n".join(lines) + "\n"


def _zip_add_bytes(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    zf.writestr(name, data)


def render_package_zip(pkg: dict[str, Any], receipt: dict[str, Any] | None = None) -> bytes:
    """渲染初版/补正包的冻结档案 ZIP。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        manifest = {
            "档案包": {k: v for k, v in pkg.items() if k != "成员"},
            "成员清单": [
                {
                    "证据编号": m["证据编号"],
                    "证据名称": m["证据名称"],
                    "来源模块": m["来源模块"],
                    "记录id": m["记录id"],
                    "打包时状态": m["打包时状态"],
                    "快照哈希": m["快照哈希"],
                }
                for m in pkg.get("成员", [])
            ],
        }
        _zip_add_bytes(zf, "档案包清单.json", _json_bytes(manifest))
        _zip_add_bytes(zf, "档案包说明.md", package_markdown(pkg, receipt=receipt).encode("utf-8"))
        for m in pkg.get("成员", []):
            code = m["证据编号"]
            _zip_add_bytes(
                zf,
                f"证据_{code}_{m.get('来源模块')}.json",
                _json_bytes(m.get("快照", {})),
            )
        if receipt:
            _zip_add_bytes(zf, "原签收单.json", _json_bytes(receipt))
        _zip_add_bytes(
            zf,
            "校验信息.txt",
            (
                f"包号：{pkg.get('包号')}\n"
                f"内容哈希：{pkg.get('内容哈希') or digest(canonical(pkg.get('成员', [])))}\n"
                "说明：本文件为组建档案包时点的冻结导出，补证与撤回均不修改本文件。\n"
            ).encode("utf-8"),
        )
    return buf.getvalue()


def comparison_markdown(comparison: dict[str, Any], *, title: str = "原签收与实际归档版本比对") -> str:
    lines = [f"# {title}", ""]
    for row in comparison.get("rows", []):
        lines.append(
            f"- {row.get('原签收项')}｜{row.get('签收时版本')} → {row.get('实际归档')}：{row.get('结论')}"
        )
    if comparison.get("结论"):
        lines += ["", f"**比对结论**：{comparison['结论']}"]
    return "\n".join(lines) + "\n"


def render_file_zip(
    file: dict[str, Any],
    receipt: dict[str, Any] | None = None,
    *,
    original_receipt: dict[str, Any] | None = None,
    cross_comparison: dict[str, Any] | None = None,
) -> bytes:
    """渲染正式档案文件 ZIP（实际归入版本 + 随卷比对 + 原签收跨版本比对）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _zip_add_bytes(zf, "正式档案清单.json", _json_bytes(file))
        _zip_add_bytes(
            zf,
            "正式档案说明.md",
            formal_markdown(file, receipt=receipt).encode("utf-8"),
        )
        for m in file.get("成员", []):
            snap = m.get("归档快照", m.get("快照", {}))
            _zip_add_bytes(
                zf,
                f"归入证据_{m.get('证据编号')}_{m.get('来源模块')}.json",
                _json_bytes(snap),
            )
        if receipt:
            _zip_add_bytes(zf, "来源签收单.json", _json_bytes(receipt))
        # 交给查档人的「原签收单」（同故障最早一单，即 C18 初版签收单）与本次实际
        # 归档版本的跨版本比对单独成档，下载正式档案后即可完成原签收比对。
        if original_receipt:
            safe_no = str(original_receipt.get("签收单号", "")).replace("/", "_")
            _zip_add_bytes(zf, f"原始签收单_{safe_no}.json", _json_bytes(original_receipt))
        if cross_comparison:
            _zip_add_bytes(
                zf,
                "原签收与实际归档比对.md",
                comparison_markdown(cross_comparison).encode("utf-8"),
            )
        _zip_add_bytes(
            zf,
            "校验信息.txt",
            (
                f"档案号：{file.get('档案号')}\n"
                f"柜号：{file.get('柜号')}\n"
                f"内容哈希：{file.get('内容哈希', '')}\n"
                "说明：本文件为柜台正式归档时实际归入的证据版本；"
                "初版包内容与原签收单冻结不变，补证以新包办理。\n"
            ).encode("utf-8"),
        )
    return buf.getvalue()


def artifact_filename(kind: str, code: str, ext: str) -> str:
    ascii_code = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in code)
    return f"{kind}-{ascii_code}.{ext}"
