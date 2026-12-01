"""弱网补充取证路由：在线索取证进度、逐件回执、临时受理与正式接防。

前缀 /api/forensics，注册在通用资源路由之前，避免被 /api/{module} 抢占。
业务规则违例统一返回 200 + {ok: False, message}，与动作接口契约保持一致。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import forensics

router = APIRouter(prefix="/api/forensics", tags=["弱网补充取证"])


class ManifestPayload(BaseModel):
    photo_ids: list[str] = Field(default_factory=list)


class LocationPayload(BaseModel):
    note: str
    team: str | None = None


class PhotoPayload(BaseModel):
    photo_id: str
    team: str | None = None


class TempAcceptancePayload(BaseModel):
    incident_id: int
    team: str | None = None
    vehicle: str | None = None
    basis: str | None = None


class IncidentResponsePayload(BaseModel):
    incident_id: int
    stage: str
    team: str | None = None
    vehicle: str | None = None
    note: str | None = None


class FormalHandoverPayload(BaseModel):
    team: str | None = None
    vehicle: str | None = None
    handler: str | None = None


def _fail(message: str) -> dict[str, Any]:
    return {"ok": False, "message": message}


@router.get("/clues/{clue_id}")
def get_forensics_review(clue_id: int) -> dict[str, Any]:
    """回查实际响应、未办（缺失）证据和唯一负责方。"""
    try:
        return {"ok": True, "message": "取证进度回查完成", **forensics.review(clue_id)}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/manifest")
def declare_manifest(clue_id: int, payload: ManifestPayload) -> dict[str, Any]:
    """登记应补照片清单，弱网重试始终落在原线索上。"""
    try:
        data = forensics.declare_manifest(clue_id, payload.photo_ids)
        return {"ok": True, "message": "应补照片清单已登记", **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/location")
def submit_location(clue_id: int, payload: LocationPayload) -> dict[str, Any]:
    """补交位置说明并出具逐件接收回执（可先于照片单独送达）。"""
    try:
        data = forensics.submit_location(clue_id, payload.note, payload.team)
        duplicated = data.get("duplicated", False)
        message = "位置说明已重复提交，沿用原回执，只记一次" if duplicated else "位置说明已接收并出具回执"
        return {"ok": True, "message": message, **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/photos")
def upload_photo(clue_id: int, payload: PhotoPayload) -> dict[str, Any]:
    """照片逐张补传、逐件回执；同一照片重复提交只记一次。"""
    try:
        data = forensics.upload_photo(clue_id, payload.photo_id, payload.team)
        duplicated = data.get("duplicated", False)
        message = "照片补传回执重复提交，只记一次" if duplicated else "照片已接收并出具回执"
        return {"ok": True, "message": message, **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/temp-acceptance")
def create_temp_acceptance(clue_id: int, payload: TempAcceptancePayload) -> dict[str, Any]:
    """缺图时突发事件值班组凭临时处置受理联续办临时处置。"""
    try:
        data = forensics.create_temp_acceptance(
            clue_id,
            payload.incident_id,
            team=payload.team,
            vehicle=payload.vehicle,
            basis=payload.basis,
        )
        return {"ok": True, "message": "临时处置受理联已建立，值班组续办临时处置", **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/incident-response")
def record_incident_response(clue_id: int, payload: IncidentResponsePayload) -> dict[str, Any]:
    """突发事件接收受理联后的现场响应（待命/出车/到场），不改变负责方。"""
    try:
        data = forensics.respond_incident(
            clue_id,
            payload.incident_id,
            payload.stage,
            team=payload.team,
            vehicle=payload.vehicle,
            note=payload.note,
        )
        return {"ok": True, "message": "突发事件现场响应已记录", **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))


@router.post("/clues/{clue_id}/formal-handover")
def formal_handover(clue_id: int, payload: FormalHandoverPayload) -> dict[str, Any]:
    """材料齐备后正式接收组到场接防，临时受理联让位且历史可查。"""
    try:
        data = forensics.formal_handover(
            clue_id, team=payload.team, vehicle=payload.vehicle, handler=payload.handler
        )
        if data.get("duplicated"):
            message = "有效正式处置承诺已存在，不重复建立"
        else:
            message = "正式移交接防完成，临时处置受理联已让位并留存可查"
        return {"ok": True, "message": message, **data}
    except forensics.ForensicsError as exc:
        return _fail(str(exc))
