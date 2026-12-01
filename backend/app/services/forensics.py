"""弱网补充取证领域服务。

业务背景：
    违法线索现场常处弱网环境，材料只能分片、重试补交。原先的「补充取证」
    动作仅把线索打回草稿，无法表达"已收到什么、还缺什么、谁在现场负责"。

本服务在同一条线索（illegal_clue 记录）上维护在线取证进度，不另开线索：
    - 位置说明、照片补传均逐件登记接收回执，重复提交只记一次；
    - 照片尚未传齐时，由突发事件值班组凭「临时处置受理联」续办临时处置；
    - 材料补齐、正式接收组到场后办理接防，临时受理联被唯一的正式承诺替代；
    - 同一现场始终只有一个有效负责方（临时承诺与正式承诺互斥）；
    - 材料尚缺不允许正式移交完毕，原临时受理及其结果长期可查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

CLUE_MODULE = "illegal_clue"
INCIDENT_MODULE = "incident"

# 处置承诺的两种负责方类型
TEMP_PARTY = "突发事件值班组"
FORMAL_PARTY = "正式接收组"


class ForensicsError(Exception):
    """业务规则违例：路由层统一转成 ok=False 的可读提示。"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _clue(clue_id: int) -> dict[str, Any]:
    entry = store.find(CLUE_MODULE, clue_id)
    if entry is None:
        raise ForensicsError(f"线索 {clue_id} 不存在或已归档")
    return entry


def evidence_of(entry: dict[str, Any]) -> dict[str, Any]:
    """取（并惰性初始化）线索上的在线取证进度。

    所有补交都挂在原线索记录上，重试时从原线索即可看到已接收材料与缺口，
    不会因断线重传另开一条线索。
    """
    evidence = entry.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {
            "location_note": None,
            "location_receipt_no": None,
            "required_photo_ids": [],
            "received_photos": {},          # photo_id -> 接收回执
            "receipts": [],                 # 全部逐件接收回执（含历史）
            "receipt_seq": 0,
            "temp_acceptance": None,        # 当前有效临时处置受理联
            "temp_history": [],             # 历史临时受理（接防后仍可查）
            "formal_commitment": None,      # 当前有效正式处置承诺
            "formal_history": [],           # 历史正式承诺
            "events": [],
        }
        entry["evidence"] = evidence
    return evidence


def _next_receipt_no(evidence: dict[str, Any], entry: dict[str, Any]) -> str:
    evidence["receipt_seq"] = int(evidence.get("receipt_seq", 0)) + 1
    code = entry.get("线索编号") or f"CLUE-{entry.get('id')}"
    return f"JZ-{code}-{evidence['receipt_seq']:03d}"


def _record_receipt(
    evidence: dict[str, Any],
    entry: dict[str, Any],
    *,
    kind: str,
    team: str,
    photo_id: str | None = None,
) -> dict[str, Any]:
    receipt = {
        "receipt_no": _next_receipt_no(evidence, entry),
        "kind": kind,
        "photo_id": photo_id,
        "team": team,
        "status": "已接收",
        "received_at": _now(),
    }
    evidence["receipts"].append(receipt)
    return receipt


def _log_event(evidence: dict[str, Any], action: str, detail: str) -> None:
    evidence.setdefault("events", []).append(
        {"at": _now(), "action": action, "detail": detail}
    )


def declare_manifest(clue_id: int, photo_ids: list[str]) -> dict[str, Any]:
    """登记本线索应补交的照片清单（弱网下先声明、再逐张补传）。"""
    entry = _clue(clue_id)
    evidence = evidence_of(entry)
    declared: list[str] = []
    for raw in photo_ids or []:
        photo_id = str(raw).strip()
        if photo_id and photo_id not in declared:
            declared.append(photo_id)
    if not declared:
        raise ForensicsError("照片清单不能为空，至少声明一张应补照片")
    # 已接收的照片在清单调整后仍然保留，避免重试声明抹掉接收进度。
    merged = list(dict.fromkeys([*evidence["required_photo_ids"], *declared]))
    evidence["required_photo_ids"] = merged
    _log_event(evidence, "声明照片清单", f"应补照片 {len(merged)} 张：{ '、'.join(merged) }")
    return review(clue_id)


def submit_location(clue_id: int, note: str, team: str | None = None) -> dict[str, Any]:
    """补交位置说明并出具逐件接收回执。

    弱网现场可以先只送位置说明，使现场请求具备可办理条件；重复提交同一份
    位置说明不重复登记，只返回原回执。
    """
    entry = _clue(clue_id)
    evidence = evidence_of(entry)
    text = str(note or "").strip()
    if not text:
        raise ForensicsError("位置说明内容不能为空")
    receiver = str(team or "平台接收").strip() or "平台接收"

    if evidence.get("location_note"):
        receipt_no = evidence.get("location_receipt_no")
        _log_event(evidence, "位置说明重复提交", f"沿用原回执 {receipt_no}，不重复登记")
        return {
            "clue_id": clue_id,
            "duplicated": True,
            "receipt_no": receipt_no,
            "review": review(clue_id),
        }

    evidence["location_note"] = text
    receipt = _record_receipt(evidence, entry, kind="位置说明", team=receiver)
    evidence["location_receipt_no"] = receipt["receipt_no"]
    _log_event(evidence, "接收位置说明", f"回执 {receipt['receipt_no']}（{receiver}）")
    return {
        "clue_id": clue_id,
        "duplicated": False,
        "receipt_no": receipt["receipt_no"],
        "review": review(clue_id),
    }


def upload_photo(clue_id: int, photo_id: str, team: str | None = None) -> dict[str, Any]:
    """逐张补传照片并出具逐件接收回执；同一照片重复提交只记一次。"""
    entry = _clue(clue_id)
    evidence = evidence_of(entry)
    pid = str(photo_id or "").strip()
    if not pid:
        raise ForensicsError("照片标识不能为空")
    receiver = str(team or "平台接收").strip() or "平台接收"

    existing = evidence["received_photos"].get(pid)
    if existing is not None:
        _log_event(evidence, "照片补传重复提交", f"照片 {pid} 沿用回执 {existing['receipt_no']}，只记一次")
        return {
            "clue_id": clue_id,
            "photo_id": pid,
            "duplicated": True,
            "receipt_no": existing["receipt_no"],
            "review": review(clue_id),
        }

    # 现场补传的照片自动并入应补清单，保证"已接收"与"仍缺失"口径一致。
    if pid not in evidence["required_photo_ids"]:
        evidence["required_photo_ids"].append(pid)
    receipt = _record_receipt(evidence, entry, kind="照片", team=receiver, photo_id=pid)
    evidence["received_photos"][pid] = receipt
    _log_event(evidence, "接收补传照片", f"照片 {pid} 回执 {receipt['receipt_no']}（{receiver}）")
    return {
        "clue_id": clue_id,
        "photo_id": pid,
        "duplicated": False,
        "receipt_no": receipt["receipt_no"],
        "review": review(clue_id),
    }


def missing_photo_ids(evidence: dict[str, Any]) -> list[str]:
    return [pid for pid in evidence["required_photo_ids"] if pid not in evidence["received_photos"]]


def materials_complete(evidence: dict[str, Any]) -> bool:
    """材料齐备 = 已有位置说明、已声明照片清单且照片全部传齐。"""
    return (
        bool(evidence.get("location_note"))
        and bool(evidence.get("required_photo_ids"))
        and not missing_photo_ids(evidence)
    )


def active_commitment(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """当前现场唯一有效处置承诺（正式承诺优先于临时承诺）。"""
    formal = evidence.get("formal_commitment")
    if formal and formal.get("status") == "有效":
        return formal
    temp = evidence.get("temp_acceptance")
    if temp and temp.get("status") == "有效":
        return temp
    return None


def create_temp_acceptance(
    clue_id: int,
    incident_id: int,
    *,
    team: str | None = None,
    vehicle: str | None = None,
    basis: str | None = None,
) -> dict[str, Any]:
    """缺图时由突发事件值班组凭临时处置受理联续办临时处置。

    约束：
      - 照片未传齐才允许走临时受理（材料齐备应直接等正式接防）；
      - 同一现场不能同时存在两份有效处置承诺。
    """
    entry = _clue(clue_id)
    evidence = evidence_of(entry)

    incident = store.find(INCIDENT_MODULE, incident_id)
    if incident is None:
        raise ForensicsError(f"突发事件 {incident_id} 不存在，无法凭以续办临时处置")

    if not evidence.get("location_note"):
        raise ForensicsError("尚未接收到位置说明，现场请求不可办理，不能建立临时处置受理联")
    if materials_complete(evidence):
        raise ForensicsError("材料已齐备，应办理正式移交接防，不再建立临时处置受理联")

    current = active_commitment(evidence)
    if current is not None:
        raise ForensicsError(
            f"现场已有有效处置承诺（{current['party']}，{current['commitment_no']}），不能重复建立"
        )

    duty_team = str(team or TEMP_PARTY).strip() or TEMP_PARTY
    seq = len(evidence.get("temp_history", [])) + 1
    code = entry.get("线索编号") or f"CLUE-{entry.get('id')}"
    commitment = {
        "commitment_no": f"LS-{code}-{seq:03d}",
        "kind": "临时处置受理联",
        "party": duty_team,
        "incident_id": incident_id,
        "vehicle": str(vehicle or "").strip(),
        "basis": str(basis or "照片传输中断，材料暂缺，凭临时处置受理联续办").strip(),
        "status": "有效",
        "created_at": _now(),
        "closed_at": None,
        "result": None,
    }
    evidence["temp_acceptance"] = commitment
    evidence.setdefault("temp_history", []).append(commitment)
    incident.setdefault("temp_responses", []).append(
        {
            "clue_id": clue_id,
            "commitment_no": commitment["commitment_no"],
            "team": duty_team,
            "stage": "受理联续办",
            "at": commitment["created_at"],
        }
    )
    _log_event(
        evidence,
        "建立临时处置受理联",
        f"{duty_team} 凭突发事件 {incident_id} 续办临时处置（{commitment['commitment_no']}）",
    )
    return {"clue_id": clue_id, "commitment": commitment, "review": review(clue_id)}


def respond_incident(
    clue_id: int,
    incident_id: int,
    stage: str,
    *,
    team: str | None = None,
    vehicle: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """突发事件接收临时处置受理联后的现场响应记录（待命/出车/到场等）。

    响应只追加在突发事件与线索事件流上，不改变负责方归属；负责方仍由
    有效处置承诺唯一决定。
    """
    entry = _clue(clue_id)
    evidence = evidence_of(entry)
    incident = store.find(INCIDENT_MODULE, incident_id)
    if incident is None:
        raise ForensicsError(f"突发事件 {incident_id} 不存在")

    stage_text = str(stage or "").strip()
    if not stage_text:
        raise ForensicsError("响应阶段（如待命、出车、到场）不能为空")
    resp_team = str(team or TEMP_PARTY).strip() or TEMP_PARTY

    record = {
        "clue_id": clue_id,
        "commitment_no": (evidence.get("temp_acceptance") or {}).get("commitment_no"),
        "team": resp_team,
        "stage": stage_text,
        "vehicle": str(vehicle or "").strip(),
        "note": str(note or "").strip(),
        "at": _now(),
    }
    incident.setdefault("temp_responses", []).append(record)
    _log_event(evidence, "突发事件现场响应", f"{resp_team}：{stage_text}")
    return {"clue_id": clue_id, "incident_id": incident_id, "response": record, "review": review(clue_id)}


def formal_handover(
    clue_id: int,
    *,
    team: str | None = None,
    vehicle: str | None = None,
    handler: str | None = None,
) -> dict[str, Any]:
    """材料齐备后正式接收组到场接防，用对应处置回执继续审核移交。

    约束：
      - 位置说明与全部照片回执齐备，否则不允许正式移交完毕；
      - 接防成功后临时受理联标记为「已接防」并保留结果可查，正式承诺成为
        现场唯一有效负责方；
      - 已有有效正式承诺时不重复建立。
    """
    entry = _clue(clue_id)
    evidence = evidence_of(entry)

    if not evidence.get("location_note"):
        raise ForensicsError("位置说明尚未接收，不能正式移交")
    missing = missing_photo_ids(evidence)
    if not evidence.get("required_photo_ids"):
        raise ForensicsError("尚未声明应补照片清单，不能正式移交")
    if missing:
        raise ForensicsError(f"仍缺 {len(missing)} 张照片（{ '、'.join(missing) }），材料尚缺不能正式移交完毕")

    existing = evidence.get("formal_commitment")
    if existing and existing.get("status") == "有效":
        _log_event(evidence, "正式移交重复请求", f"沿用有效正式承诺 {existing['commitment_no']}，不重复建立")
        return {"clue_id": clue_id, "commitment": existing, "review": review(clue_id), "duplicated": True}

    formal_team = str(team or FORMAL_PARTY).strip() or FORMAL_PARTY
    code = entry.get("线索编号") or f"CLUE-{entry.get('id')}"
    seq = len(evidence.get("formal_history", [])) + 1
    related_receipts = [evidence["location_receipt_no"], *[
        evidence["received_photos"][pid]["receipt_no"]
        for pid in evidence["required_photo_ids"]
        if pid in evidence["received_photos"]
    ]]
    commitment = {
        "commitment_no": f"ZS-{code}-{seq:03d}",
        "kind": "正式处置承诺",
        "party": formal_team,
        "vehicle": str(vehicle or "").strip(),
        "handler": str(handler or "").strip(),
        "status": "有效",
        "related_receipts": [r for r in related_receipts if r],
        "created_at": _now(),
        "closed_at": None,
        "result": None,
    }
    evidence["formal_commitment"] = commitment
    evidence.setdefault("formal_history", []).append(commitment)

    # 临时受理联让位：同一现场只能有一个负责方，历史与结果保留可查。
    temp = evidence.get("temp_acceptance")
    if temp and temp.get("status") == "有效":
        temp["status"] = "已接防"
        temp["closed_at"] = commitment["created_at"]
        temp["result"] = f"由 {formal_team} 持正式处置承诺 {commitment['commitment_no']} 接防"
    evidence["temp_acceptance"] = None

    _log_event(
        evidence,
        "正式移交接防",
        f"{formal_team} 持 {commitment['commitment_no']} 接防，关联处置回执 {len(commitment['related_receipts'])} 份",
    )
    return {"clue_id": clue_id, "commitment": commitment, "review": review(clue_id), "duplicated": False}


def review(clue_id: int) -> dict[str, Any]:
    """回查单条线索的实际响应、未办（缺失）证据与唯一负责方。"""
    entry = _clue(clue_id)
    evidence = evidence_of(entry)
    missing = missing_photo_ids(evidence)
    current = active_commitment(evidence)

    incident_ids = sorted({
        c.get("incident_id")
        for c in evidence.get("temp_history", [])
        if c.get("incident_id") is not None
    })
    responses: list[dict[str, Any]] = []
    for incident_id in incident_ids:
        incident = store.find(INCIDENT_MODULE, incident_id)
        if incident is None:
            continue
        responses.extend(
            record for record in incident.get("temp_responses", [])
            if record.get("clue_id") == clue_id
        )

    return {
        "clue_id": clue_id,
        "线索编号": entry.get("线索编号"),
        "status": entry.get("status"),
        "location_note": evidence.get("location_note"),
        "location_receipt_no": evidence.get("location_receipt_no"),
        "required_photo_ids": list(evidence.get("required_photo_ids", [])),
        "received_photo_ids": list(evidence.get("received_photos", {}).keys()),
        "missing_photo_ids": missing,
        "materials_complete": materials_complete(evidence),
        "receipts": list(evidence.get("receipts", [])),
        "active_temp_acceptance": evidence.get("temp_acceptance"),
        "temp_history": list(evidence.get("temp_history", [])),
        "active_formal_commitment": evidence.get("formal_commitment"),
        "formal_history": list(evidence.get("formal_history", [])),
        "responsible_party": current,
        "incident_responses": responses,
        "events": list(evidence.get("events", [])),
    }
