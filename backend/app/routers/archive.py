"""联合归档路由：故障维修档案包的建档、签收、调阅、归档、补正待办与产物下载。

路径全部位于 /api/archive 下；在路由汇总中先于通用 /api/{module} 资源路由注册，
其中带 int 约束的通用条目路由也不会与本路由的多段路径冲突。
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Query, Response

from app.services.archive import ArchiveError, archive_service

router = APIRouter(prefix="/api/archive", tags=["联合归档"])


def _handle(error: ArchiveError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.message)


def _download_response(content: bytes, media_type: str, filename: str) -> Response:
    quoted = quote(filename)
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "") or "archive"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted}'
            )
        },
    )


@router.get("")
def list_archive_index() -> dict[str, Any]:
    """档案包列表（与通用分页契约兼容的入口）。"""
    packages = archive_service.list_packages()
    return {"items": packages, "total": len(packages), "page": 1, "size": len(packages)}


@router.get("/state")
def archive_state() -> dict[str, Any]:
    return archive_service.state()


@router.post("/scenario/reset")
def reset_scenario() -> dict[str, Any]:
    """把 S11 场景恢复到任务书给定的开场状态（重复验收/演示用）。"""
    return archive_service.reset_scenario()


@router.get("/packages")
def list_packages(
    fault: str | None = Query(default=None),
    cabinet: str | None = Query(default=None),
) -> dict[str, Any]:
    items = archive_service.list_packages(fault=fault, cabinet=cabinet)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/packages")
def create_package(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return archive_service.build_package(payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/packages/{package_ref}")
def get_package(package_ref: str) -> dict[str, Any]:
    try:
        return archive_service.get_package(package_ref)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/packages/{package_ref}/download")
def download_package(
    package_ref: str, fmt: str = Query(default="zip", pattern="^(zip|json|md)$")
) -> Response:
    try:
        content, media_type, filename = archive_service.package_artifact(package_ref, fmt)
    except ArchiveError as exc:
        raise _handle(exc) from exc
    return _download_response(content, media_type, filename)


@router.post("/packages/{package_ref}/submit")
def submit_package(
    package_ref: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.submit_package(package_ref, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.post("/packages/{package_ref}/sign")
def sign_package(
    package_ref: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.sign_package(package_ref, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.post("/packages/{package_ref}/archive")
def archive_package(
    package_ref: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.archive_package(package_ref, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/receipts")
def list_receipts() -> dict[str, Any]:
    return {"items": archive_service.list_receipts(), "total": len(archive_service.list_receipts())}


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    try:
        return archive_service.get_receipt(receipt_no)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/receipts/{receipt_no}/download")
def download_receipt(
    receipt_no: str, fmt: str = Query(default="md", pattern="^(md|json)$")
) -> Response:
    try:
        content, media_type, filename = archive_service.receipt_artifact(receipt_no, fmt)
    except ArchiveError as exc:
        raise _handle(exc) from exc
    return _download_response(content, media_type, filename)


@router.post("/receipts/{receipt_no}/deliver")
def deliver_receipt(
    receipt_no: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.deliver_receipt(receipt_no, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/files")
def list_files() -> dict[str, Any]:
    files = archive_service.list_files()
    return {"items": files, "total": len(files)}


@router.get("/files/{file_ref}")
def get_file(file_ref: str) -> dict[str, Any]:
    try:
        return archive_service.get_file(file_ref)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/files/{file_ref}/download")
def download_file(
    file_ref: str, fmt: str = Query(default="zip", pattern="^(zip|json|md)$")
) -> Response:
    try:
        content, media_type, filename = archive_service.file_artifact(file_ref, fmt)
    except ArchiveError as exc:
        raise _handle(exc) from exc
    return _download_response(content, media_type, filename)


@router.get("/todos")
def list_todos(status: str | None = Query(default=None)) -> dict[str, Any]:
    items = archive_service.list_todos(status=status)
    return {"items": items, "total": len(items)}


@router.post("/todos/{todo_ref}/complete")
def complete_todo(
    todo_ref: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.complete_todo(todo_ref, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.post("/faults/{fault_code}/remedy")
def dispatch_remedy(
    fault_code: str, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    try:
        return archive_service.dispatch_remedy(fault_code, payload)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/faults/{fault_code}/dossier")
def fault_dossier(fault_code: str) -> dict[str, Any]:
    try:
        return archive_service.dossier(fault_code)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/cabinets/{cabinet}")
def cabinet_view(cabinet: str) -> dict[str, Any]:
    try:
        return archive_service.cabinet_view(cabinet)
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/retrieve")
def retrieve_get(
    cabinet: str | None = Query(default=None),
    fault: str | None = Query(default=None),
    evidence: str | None = Query(default=None),
    mode: str = Query(default="trial", pattern="^(trial|formal)$"),
    operator: str = Query(default="查档人"),
) -> dict[str, Any]:
    try:
        return archive_service.retrieve(
            cabinet=cabinet, fault=fault, evidence=evidence, mode=mode, operator=operator
        )
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.post("/retrieve")
def retrieve_post(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return archive_service.retrieve(
            cabinet=payload.get("cabinet"),
            fault=payload.get("fault"),
            evidence=payload.get("evidence"),
            mode=str(payload.get("mode") or "trial"),
            operator=str(payload.get("operator") or "查档人"),
        )
    except ArchiveError as exc:
        raise _handle(exc) from exc


@router.get("/compare")
def compare(
    receipt_no: str | None = Query(default=None),
    file_ref: str | None = Query(default=None),
    cabinet: str | None = Query(default=None),
    fault: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        return archive_service.compare(
            receipt_no=receipt_no,
            file_ref=file_ref,
            cabinet=cabinet,
            fault=fault,
        )
    except ArchiveError as exc:
        raise _handle(exc) from exc
