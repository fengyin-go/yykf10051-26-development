"""养护方案领域服务：方案确认时锁定弯沉采用依据，同一测点只签发一个处置。"""
from __future__ import annotations

from typing import Any

from app.correction import (
    PROJECT_THRESHOLD,
    parse_number,
    requested_table,
    table_candidates,
    table_for,
)
from app.services.base import BaseModuleService
from app.store import store


CONFIRM_ACTION = "方案确认"


class RepairService(BaseModuleService):
    MODULE = "repair"
    ENTITY = "养护方案"
    OPERATION_TERM = CONFIRM_ACTION
    ACTION_HOLD = None
    LIST_FIELDS = [
        "方案编号", "病害类型", "处置措施", "弯沉编号", "采用校正表", "校正值",
        "原始读数", "原始轴重", "校正仪器", "项目门槛", "处置依据", "预估造价", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["方案编号", "病害类型", "处置措施"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {CONFIRM_ACTION: "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def correction_detail(self, entry_id: int) -> dict[str, Any] | None:
        """方案侧的采用凭据：原始轴重、候选表与锁定的采纳结果。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        number = str(entry.get("弯沉编号") or "").strip()
        record = self._confirmed_deflection(number) if number else None
        source = record or entry
        # 方案一旦确认，原始读数与原始轴重以方案自身留存的快照为准，
        # 新一轮测量即使登记在同一测点也不能改写这里。
        raw = parse_number(entry.get("原始读数"))
        axle = parse_number(entry.get("原始轴重"))
        if raw is None:
            raw = parse_number(source.get("原始读数") or source.get("弯沉数值"))
        if axle is None:
            axle = parse_number(source.get("原始轴重") or source.get("加载轴重"))
        instrument = str(source.get("校正仪器") or source.get("仪器") or "BEN-01")
        adopted = str(entry.get("采用校正表") or source.get("采用校正表") or "")
        value = parse_number(entry.get("校正值"))
        if value is None:
            value = parse_number(source.get("校正值"))
        table = table_for(adopted) if adopted else None
        candidates = table_candidates(raw, axle, instrument)
        if table is not None and value is not None:
            for item in candidates:
                if item["key"] == table["key"]:
                    # 采用凭据以方案锁定的结果为准，重新推算仅用于对照。
                    item["adopted_result"] = value
        return {
            "id": entry["id"],
            "弯沉编号": number,
            "原始读数": raw if raw is not None else entry.get("原始读数"),
            "加载轴重": axle if axle is not None else entry.get("原始轴重"),
            "仪器": instrument,
            "项目门槛": entry.get("项目门槛", PROJECT_THRESHOLD),
            "候选": candidates,
            "已采用": (
                {
                    "采用校正表": adopted,
                    "校正值": value,
                    "处置建议": entry.get("处置措施") or "",
                    "原始读数": raw,
                    "原始轴重": axle,
                    "校正仪器": entry.get("校正仪器") or instrument,
                }
                if adopted
                else None
            ),
            "locked": bool(entry.get("方案锁定")) or entry.get("status") == "已确认",
        }

    def before_action(self, entry, action, values):
        if action != CONFIRM_ACTION:
            return ""
        number = str(entry.get("弯沉编号") or values.get("弯沉编号") or "").strip()
        if not number:
            return ""
        record = self._confirmed_deflection(number)
        if record is None:
            return f"弯沉 {number} 尚未签发校正结果，方案不能确认"

        chosen, chosen_names, requested = requested_table(values)
        if len(chosen_names) > 1:
            return (
                f"同一次方案确认只能采用一张校正表，收到：{'、'.join(chosen_names)}；"
                "同一测点不能同时采纳两个处置"
            )
        if requested and chosen is None:
            return f"未知校正表「{requested}」，方案不能按它确认"
        adopted_name = str(record.get("采用校正表") or "").strip()
        if chosen and chosen["name"] != adopted_name:
            return (
                f"弯沉 {number} 已按{adopted_name}签发，方案不能改用{chosen['name']}确认；"
                "如确需换表，应先撤回并重新登记一轮测量"
            )

        other = next(
            (
                row for row in store.rows("repair")
                if row.get("id") != entry.get("id")
                and str(row.get("弯沉编号") or "").strip() == number
                and row.get("status") == "已确认"
            ),
            None,
        )
        plan_number = str(entry.get("方案编号") or entry.get("id") or "")
        if other is not None:
            return (
                f"弯沉 {number} 已由方案 {other.get('方案编号')} 确认处置，"
                f"方案 {plan_number} 不能对同点再签发第二个处置"
            )

        entry["弯沉编号"] = number
        entry["采用校正表"] = adopted_name
        entry["校正表来源"] = record.get("校正表来源") or ""
        entry["校正仪器"] = record.get("校正仪器") or record.get("仪器") or ""
        entry["校正值"] = record.get("校正值")
        entry["原始读数"] = record.get("原始读数") or record.get("弯沉数值")
        entry["原始轴重"] = record.get("原始轴重") or record.get("加载轴重")
        entry["项目门槛"] = record.get("项目门槛", PROJECT_THRESHOLD)
        entry["处置措施"] = record.get("处置建议") or entry.get("处置措施")
        entry["处置依据"] = record.get("处置依据") or ""
        entry["弯沉记录"] = record.get("id")
        entry["方案锁定"] = True
        return ""

    @staticmethod
    def _confirmed_deflection(number: str) -> dict[str, Any] | None:
        rows = [
            row for row in store.rows("deflection")
            if str(row.get("弯沉编号") or "").strip() == number
        ]

        def issued(row: dict[str, Any]) -> bool:
            return bool(row.get("采用校正表")) and parse_number(row.get("校正值")) is not None

        confirmed = [row for row in rows if row.get("status") == "已确认" and issued(row)]
        if confirmed:
            return sorted(confirmed, key=lambda row: int(row.get("id", 0)))[-1]
        return None
