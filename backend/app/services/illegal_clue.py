"""违法线索领域服务。

在通用骨架之上覆盖两点弱网补充取证规则：
1. 「补充取证」不再只是把线索打回草稿，同时在原线索上初始化在线取证进度，
   位置说明与照片补传的逐件回执都挂在同一条记录上，断线重试不另开线索；
2. 已进入补充取证流程的线索，「审核移交」必须在位置说明与全部照片回执
   齐备、且由正式接收组接防后才能执行，材料尚缺不允许正式移交完毕。
"""
from __future__ import annotations

from app.services import forensics
from app.services.base import BaseModuleService


class IllegalClueService(BaseModuleService):
    MODULE = "illegal_clue"
    ENTITY = "线索"
    OPERATION_TERM = "审核移交"
    LIST_FIELDS = ["线索编号", "违法类型", "发现地点", "发现时间", "取证情况", "移交单位", "线索状态", "备注说明"]
    REQUIRED_FIELDS = ["线索编号", "违法类型", "发现地点"]
    STATUS_ORDER = ["草稿", "待审核", "已移交", "已反馈"]
    ACTION_RULES = {"审核移交": "已移交", "补充取证": "草稿", "确认反馈": "已反馈"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "补充取证":
            # 在原线索上建立/复用取证进度，已接收材料与缺口都可从原线索查看。
            evidence = forensics.evidence_of(entry)
            forensics._log_event(evidence, "补充取证", "线索转回草稿，进入在线补交取证流程")
            return super().run_action(entry_id, action)

        if action == "审核移交" and isinstance(entry.get("evidence"), dict):
            evidence = entry["evidence"]
            if not evidence.get("location_note"):
                return None, "位置说明尚未接收，不能审核移交"
            missing = forensics.missing_photo_ids(evidence)
            if missing:
                return None, f"仍缺 {len(missing)} 张照片（{ '、'.join(missing) }），材料尚缺不能正式移交完毕"
            commitment = forensics.active_commitment(evidence)
            if commitment is None or commitment.get("kind") != "正式处置承诺":
                return None, "尚未由正式接收组持正式处置承诺接防，不能审核移交"
            entry["移交单位"] = commitment.get("party", entry.get("移交单位", ""))

        return super().run_action(entry_id, action)
