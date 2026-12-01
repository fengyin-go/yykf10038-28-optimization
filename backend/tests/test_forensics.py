"""弱网补充取证端到端测试。

覆盖业务叙事：
- 位置说明先送达即可办理现场请求，照片断线后在原线索上重试补交；
- 缺图时突发事件值班组凭临时处置受理联续办，待命/出车响应可回查；
- 迟到照片传齐、正式接收组到场后接防，现场始终只有一个负责方；
- 逐件回执幂等、材料不齐不能正式移交、临时受理历史长期可查。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

_clue_seq = 0


def _next_seq() -> int:
    global _clue_seq
    _clue_seq += 1
    return _clue_seq


def _create_clue(client: TestClient) -> int:
    seq = _next_seq()
    resp = client.post(
        "/api/illegal_clue",
        json={
            "values": {
                "线索编号": f"ILLE-TEST-{seq:03d}",
                "违法类型": "非法捕猎",
                "发现地点": f"弱网测试现场 {seq} 号沟",
            }
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    return int(body["entry"]["id"])


def _start_supplement(client: TestClient, clue_id: int) -> None:
    resp = client.post(f"/api/illegal_clue/{clue_id}/actions", json={"action": "补充取证"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["entry"]["status"] == "草稿"


@pytest.fixture
def clue_id(client: TestClient) -> int:
    """每条用例使用独立线索，避免共享内存仓库互相干扰。"""
    clue_id = _create_clue(client)
    _start_supplement(client, clue_id)
    return clue_id


class TestPieceReceiptsAndRetry:
    """逐件接收回执与弱网重试。"""

    def test_location_first_then_photos_with_receipts(self, client: TestClient, clue_id: int):
        # 先只送位置说明：现场请求可办理
        resp = client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "三号沟口东500米"})
        assert resp.json()["ok"] is True
        location_receipt = resp.json()["receipt_no"]

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["location_note"] == "三号沟口东500米"
        assert review["location_receipt_no"] == location_receipt

        # 声明应补照片清单
        resp = client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1", "p2", "p3"]})
        assert resp.json()["ok"] is True
        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["missing_photo_ids"] == ["p1", "p2", "p3"]
        assert review["materials_complete"] is False

        # 第一张照片送达，其余仍缺
        resp = client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"})
        assert resp.json()["ok"] is True
        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["received_photo_ids"] == ["p1"]
        assert review["missing_photo_ids"] == ["p2", "p3"]

    def test_duplicate_photo_receipt_recorded_once(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1"]})
        first = client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"}).json()
        second = client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"}).json()

        assert first["duplicated"] is False
        assert second["duplicated"] is True
        assert first["receipt_no"] == second["receipt_no"]

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        photo_receipts = [r for r in review["receipts"] if r["kind"] == "照片"]
        assert len(photo_receipts) == 1  # 重复提交只记一次
        assert review["missing_photo_ids"] == []

    def test_duplicate_location_keeps_original_receipt(self, client: TestClient, clue_id: int):
        first = client.post(
            f"/api/forensics/clues/{clue_id}/location", json={"note": "北坡拦水坝旁"}
        ).json()
        second = client.post(
            f"/api/forensics/clues/{clue_id}/location", json={"note": "北坡拦水坝旁（重发）"}
        ).json()
        assert second["duplicated"] is True
        assert second["receipt_no"] == first["receipt_no"]
        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        location_receipts = [r for r in review["receipts"] if r["kind"] == "位置说明"]
        assert len(location_receipts) == 1

    def test_retry_stays_on_same_clue(self, client: TestClient, clue_id: int):
        """上传失败重试必须从原线索查看进度，不能另开线索。"""
        before = client.get("/api/illegal_clue").json()["total"]
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "原线索位置说明"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["x1", "x2"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "x1"})
        # 模拟断线恢复后的重试：仍打同一线索
        again = client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "x1"}).json()
        assert again["ok"] is True
        after = client.get("/api/illegal_clue").json()["total"]
        assert after == before

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["clue_id"] == clue_id
        assert review["location_note"] == "原线索位置说明"
        assert review["missing_photo_ids"] == ["x2"]


class TestTempAcceptanceAndResponsibleParty:
    """缺图临时受理、现场响应与唯一负责方。"""

    def test_temp_acceptance_requires_location(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1"]})
        resp = client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance", json={"incident_id": 1}
        )
        body = resp.json()
        assert body["ok"] is False
        assert "位置说明" in body["message"]

    def test_temp_acceptance_flow_and_standby_response(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "西沟废弃矿洞"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1", "p2"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"})

        # 缺图：值班组凭受理联续办
        resp = client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance",
            json={"incident_id": 1, "team": "突发事件值班组", "vehicle": "应急皮卡-03"},
        )
        body = resp.json()
        assert body["ok"] is True
        commitment = body["commitment"]
        assert commitment["status"] == "有效"
        assert commitment["party"] == "突发事件值班组"

        # 同一现场不能同时有两份有效处置承诺
        again = client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance", json={"incident_id": 1}
        ).json()
        assert again["ok"] is False
        assert "已有有效处置承诺" in again["message"]

        # 已签待命、备好车辆、尚未出发
        resp = client.post(
            f"/api/forensics/clues/{clue_id}/incident-response",
            json={"incident_id": 1, "stage": "待命", "team": "突发事件值班组", "vehicle": "应急皮卡-03"},
        )
        assert resp.json()["ok"] is True

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["responsible_party"]["commitment_no"] == commitment["commitment_no"]
        stages = [r["stage"] for r in review["incident_responses"]]
        assert "待命" in stages
        # 响应不改变负责方
        assert review["active_temp_acceptance"] is not None
        assert review["active_formal_commitment"] is None

    def test_temp_acceptance_rejected_after_materials_complete(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "东岭垭口"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"})
        resp = client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance", json={"incident_id": 1}
        )
        assert resp.json()["ok"] is False


class TestFormalHandover:
    """正式接防、材料闸门与历史留存。"""

    def test_handover_blocked_while_materials_missing(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "南坡瞭望塔下"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1", "p2"]})
        body = client.post(f"/api/forensics/clues/{clue_id}/formal-handover", json={}).json()
        assert body["ok"] is False
        assert "仍缺 2 张照片" in body["message"]

    def test_handover_blocked_without_location(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"})
        body = client.post(f"/api/forensics/clues/{clue_id}/formal-handover", json={}).json()
        assert body["ok"] is False
        assert "位置说明" in body["message"]

    def test_full_takeover_narrative(self, client: TestClient, clue_id: int):
        # 1. 位置说明先到，照片只到一张，传输中断
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "桦树林边铁丝网缺口"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["p1", "p2", "p3"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "p1"})

        # 2. 值班组签待命、备好车辆，凭临时受理联续办（尚未出发）
        client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance",
            json={"incident_id": 1, "vehicle": "应急皮卡-03"},
        )
        client.post(
            f"/api/forensics/clues/{clue_id}/incident-response",
            json={"incident_id": 1, "stage": "待命", "vehicle": "应急皮卡-03"},
        )

        # 3. 材料未齐，审核移交被拒绝
        blocked = client.post(
            f"/api/illegal_clue/{clue_id}/actions", json={"action": "审核移交"}
        ).json()
        assert blocked["ok"] is False
        assert "不能正式移交完毕" in blocked["message"]

        # 4. 迟到照片传齐
        for pid in ("p2", "p3"):
            ok = client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": pid}).json()
            assert ok["ok"] is True

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["materials_complete"] is True
        assert review["missing_photo_ids"] == []

        # 5. 正式接收组带车到场接防
        handover = client.post(
            f"/api/forensics/clues/{clue_id}/formal-handover",
            json={"team": "正式接收组", "vehicle": "执法车-09", "handler": "李正式"},
        ).json()
        assert handover["ok"] is True
        formal = handover["commitment"]
        assert formal["kind"] == "正式处置承诺"
        # 正式承诺关联全部逐件处置回执
        assert len(formal["related_receipts"]) == 4  # 1 份位置说明 + 3 张照片

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        # 唯一负责方已切换为正式接收组
        assert review["responsible_party"]["party"] == "正式接收组"
        assert review["active_temp_acceptance"] is None
        # 原临时受理联及其结果仍可查
        assert len(review["temp_history"]) == 1
        retired = review["temp_history"][0]
        assert retired["status"] == "已接防"
        assert retired["result"] is not None
        assert retired["closed_at"] is not None

        # 6. 重复接防不产生第二份承诺
        again = client.post(f"/api/forensics/clues/{clue_id}/formal-handover", json={}).json()
        assert again["ok"] is True
        assert again["duplicated"] is True
        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert len(review["formal_history"]) == 1

        # 7. 持对应处置回执继续审核移交
        done = client.post(
            f"/api/illegal_clue/{clue_id}/actions", json={"action": "审核移交"}
        ).json()
        assert done["ok"] is True
        assert done["entry"]["status"] == "已移交"

    def test_interleaved_submissions_keep_single_responsible_party(self, client: TestClient, clue_id: int):
        """断线恢复期间交错提交正式移交与现场确认，闸门始终有效。"""
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "交错测试点位"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["a", "b"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "a"})
        client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance", json={"incident_id": 1}
        )

        # 交错：照片未齐时正式移交失败，但临时现场确认成功，负责方不变
        fail = client.post(f"/api/forensics/clues/{clue_id}/formal-handover", json={}).json()
        assert fail["ok"] is False
        ok = client.post(
            f"/api/forensics/clues/{clue_id}/incident-response",
            json={"incident_id": 1, "stage": "出车前检查"},
        ).json()
        assert ok["ok"] is True

        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "b"})
        # 再次交错：材料刚齐，正式移交成功
        success = client.post(f"/api/forensics/clues/{clue_id}/formal-handover", json={}).json()
        assert success["ok"] is True

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        parties = [
            c for c in [review["active_temp_acceptance"], review["active_formal_commitment"]]
            if c is not None and c.get("status") == "有效"
        ]
        assert len(parties) == 1  # 同一现场同一时刻只有一个有效负责方
        assert parties[0]["kind"] == "正式处置承诺"


class TestReview:
    """回查实际响应、未办证据和唯一负责方。"""

    def test_review_aggregates_response_and_gaps(self, client: TestClient, clue_id: int):
        client.post(f"/api/forensics/clues/{clue_id}/location", json={"note": "回查点位"})
        client.post(f"/api/forensics/clues/{clue_id}/manifest", json={"photo_ids": ["g1", "g2"]})
        client.post(f"/api/forensics/clues/{clue_id}/photos", json={"photo_id": "g1"})
        client.post(
            f"/api/forensics/clues/{clue_id}/temp-acceptance", json={"incident_id": 1}
        )
        client.post(
            f"/api/forensics/clues/{clue_id}/incident-response",
            json={"incident_id": 1, "stage": "待命"},
        )

        review = client.get(f"/api/forensics/clues/{clue_id}").json()
        assert review["ok"] is True
        assert review["missing_photo_ids"] == ["g2"]          # 未办证据
        assert any(r["stage"] == "待命" for r in review["incident_responses"])  # 实际响应
        assert review["responsible_party"]["party"] == "突发事件值班组"          # 唯一负责方
        assert len(review["events"]) >= 1

    def test_review_unknown_clue_reports_failure(self, client: TestClient):
        body = client.get("/api/forensics/clues/999999").json()
        assert body["ok"] is False
