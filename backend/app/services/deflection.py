"""弯沉检测领域服务：保留原始读数，按适用校正表签发采用值并同步养护待审清单。"""
from __future__ import annotations

from typing import Any

from app.correction import (
    DEFAULT_INSTRUMENT,
    PROJECT_THRESHOLD,
    candidate_by_key,
    disposition_for,
    normalize_number,
    parse_number,
    requested_table,
    table_candidates,
    table_for,
)
from app.services.base import BaseModuleService
from app.store import store


CONFIRM_ACTION = "弯沉确认"
WITHDRAW_ACTION = "撤回记录"


class DeflectionService(BaseModuleService):
    MODULE = "deflection"
    ENTITY = "弯沉"
    OPERATION_TERM = CONFIRM_ACTION
    ACTION_HOLD = None
    LIST_FIELDS = [
        "弯沉编号", "弯沉数值", "加载轴重", "原始读数", "原始轴重", "仪器",
        "本车表适用", "本车表校正值", "项目表适用", "项目表校正值",
        "采用校正表", "校正值", "处置建议", "项目门槛", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["弯沉编号", "弯沉数值", "加载轴重"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {CONFIRM_ACTION: "已确认", "提交确认": "待确认", WITHDRAW_ACTION: "已撤回"}
    NEGATIVE_ACTIONS = [WITHDRAW_ACTION]

    # ---- 原始读数与校正结果的独立核对 ----

    def raw_values(self, entry: dict[str, Any]) -> tuple[float | None, float | None, str]:
        raw = parse_number(entry.get("弯沉数值"))
        axle = parse_number(entry.get("加载轴重"))
        instrument = str(entry.get("仪器") or DEFAULT_INSTRUMENT).strip() or DEFAULT_INSTRUMENT
        return raw, axle, instrument

    def correction_detail(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        raw, axle, instrument = self.raw_values(entry)
        return {
            "id": entry["id"],
            "弯沉编号": entry.get("弯沉编号"),
            "原始读数": entry.get("弯沉数值"),
            "加载轴重": entry.get("加载轴重"),
            "仪器": instrument,
            "项目门槛": PROJECT_THRESHOLD,
            "候选": table_candidates(raw, axle, instrument),
            "已采用": (
                {
                    "采用校正表": entry.get("采用校正表"),
                    "校正值": entry.get("校正值"),
                    "处置建议": entry.get("处置建议"),
                    "原始读数": entry.get("原始读数"),
                    "原始轴重": entry.get("原始轴重"),
                }
                if entry.get("采用校正表")
                else None
            ),
        }

    # ---- 登记：只新增原始数据，不改写已签发记录 ----

    def create_entry(self, values: dict[str, Any]):
        clean = dict(values)
        if not str(clean.get("弯沉数值") or "").strip():
            clean["弯沉数值"] = clean.get("原始读数")
        if not str(clean.get("加载轴重") or "").strip():
            clean["加载轴重"] = clean.get("原始轴重")
        # 校正结论只能由确认动作产生，登记表单里带的采用结果一律忽略。
        for field in (
            "原始读数", "原始轴重", "本车表适用", "本车表校正值",
            "项目表适用", "项目表校正值", "采用校正表", "校正值",
            "处置建议", "项目门槛", "处置依据", "校正表来源", "校正锁定",
        ):
            clean.pop(field, None)
        return super().create_entry(clean)

    def after_create(self, entry):
        if not str(entry.get("仪器") or "").strip():
            entry["仪器"] = DEFAULT_INSTRUMENT
        self._refresh_candidates(entry)

    def _refresh_candidates(self, entry: dict[str, Any]) -> None:
        """把两张表各自的适用判断与校正值写回记录，原始读数保持不动。"""
        raw, axle, instrument = self.raw_values(entry)
        candidates = table_candidates(raw, axle, instrument)
        for key, prefix in (("vehicle", "本车表"), ("project", "项目表")):
            item = candidate_by_key(candidates, key)
            entry[f"{prefix}适用"] = (
                (f"是（{item['result']}）" if item["applicable"] else f"否：{item['reason']}")
                if item
                else "否"
            )
            entry[f"{prefix}校正值"] = item["result"] if item and item["applicable"] else None
        if not entry.get("原始读数"):
            entry["原始读数"] = entry.get("弯沉数值")
            entry["原始轴重"] = entry.get("加载轴重")

    # ---- 动作：签发采用值、撤回或同步养护待审清单 ----

    def before_action(self, entry, action, values):
        if action != CONFIRM_ACTION:
            if action == WITHDRAW_ACTION and self._approved_plan(entry.get("弯沉编号")):
                return "该弯沉采用结果已被已确认养护方案采用，不能撤回校正依据"
            return ""

        raw, axle, instrument = self.raw_values(entry)
        candidates = table_candidates(raw, axle, instrument)
        table, chosen_names, requested = requested_table(values)

        if len(chosen_names) > 1:
            return (
                f"同一次确认只能采用一张校正表，收到：{'、'.join(chosen_names)}；"
                "一条方案不能同时采纳两个校正结果"
            )
        if requested and table is None:
            return f"未知校正表「{requested}」，只能使用本车认证校正表或项目统一对照表"

        adopted = str(entry.get("采用校正表") or "")
        adopted_value = parse_number(entry.get("校正值"))
        if adopted and table and table["name"] != adopted:
            if self._approved_plan(entry.get("弯沉编号")) or entry.get("校正锁定"):
                return "已批准方案使用过的校正依据不能因换表而改变"
            if entry.get("status") == "已确认":
                return f"弯沉已按{adopted}签发，不能换表重算；新一轮测量请另行登记"
        if adopted and not table:
            table = table_for(adopted)
        if adopted and adopted_value is not None and table:
            candidate = candidate_by_key(candidates, table["key"])
            if candidate and candidate["applicable"] and candidate["result"] != adopted_value:
                return "换表会使已采用的校正值改变，请另行登记新一轮测量"

        if table is None:
            applicable = [item for item in candidates if item["applicable"]]
            rejected = [f"{item['name']}：{item['reason']}" for item in candidates if not item["applicable"]]
            if not applicable:
                return (
                    f"加载轴重 {normalize_number(axle) if axle is not None else entry.get('加载轴重')}"
                    " 没有任何适用校正表，不能签发校正值（" + "；".join(rejected) + "）"
                )
            if len(applicable) > 1:
                names = "、".join(item["name"] for item in applicable)
                return f"{names}均适用于本点，请指定本次采用的校正表，同一方案只能采纳一个结果"
            table = table_for(applicable[0]["key"])

        candidate = candidate_by_key(candidates, table["key"])
        if candidate is None or not candidate["applicable"]:
            reason = candidate["reason"] if candidate else "校正表不存在"
            return f"{table['name']}不适用于本点：{reason}；不得按该表确认"

        entry["原始读数"] = entry.get("弯沉数值")
        entry["原始轴重"] = entry.get("加载轴重")
        entry["校正仪器"] = instrument
        entry["采用校正表"] = table["name"]
        entry["校正表来源"] = table["source"]
        entry["校正值"] = candidate["result"]
        entry["项目门槛"] = PROJECT_THRESHOLD
        entry["处置建议"] = disposition_for(candidate["result"])
        entry["处置依据"] = (
            f"{table['name']}：原始读数 {entry.get('弯沉数值')}，"
            f"加载轴重 {entry.get('加载轴重')} → 校正值 {candidate['result']}"
        )
        entry["校核说明"] = (
            "适用区间 80～95，仪器核验通过"
            if table["instrument"]
            else "适用区间 80～95，项目统一口径"
        )
        return ""

    def after_action(self, entry, action):
        if action == CONFIRM_ACTION:
            self._sync_repair_pending(entry)

    # ---- 养护方案待审清单关联 ----

    def _approved_plan(self, deflection_number: Any) -> dict[str, Any] | None:
        number = str(deflection_number or "").strip()
        if not number:
            return None
        return next(
            (
                row for row in store.rows("repair")
                if str(row.get("弯沉编号") or "") == number and row.get("status") == "已确认"
            ),
            None,
        )

    def _sync_repair_pending(self, entry: dict[str, Any]) -> None:
        number = str(entry.get("弯沉编号") or "").strip()
        if not number:
            return
        rows = list(store.rows("repair"))
        snapshot = {
            "弯沉编号": number,
            "病害类型": "弯沉处置",
            "处置措施": entry.get("处置建议") or "",
            "采用校正表": entry.get("采用校正表") or "",
            "校正值": entry.get("校正值"),
            "原始读数": entry.get("原始读数"),
            "原始轴重": entry.get("原始轴重"),
            "项目门槛": entry.get("项目门槛", PROJECT_THRESHOLD),
            "处置依据": entry.get("处置依据") or "",
            "负责人": entry.get("负责人") or "",
            "附注": entry.get("附注") or "",
            "弯沉记录": entry.get("id"),
        }
        existing = next(
            (row for row in rows if str(row.get("弯沉编号") or "") == number), None
        )
        if existing is not None:
            # 同一测点只保留一条待审方案，换表重算只更新这一条，不并列两个处置。
            if existing.get("status") == "已确认":
                return
            existing.update(snapshot)
            existing["status"] = "待确认"
            existing["pending"] = True
            existing["abnormal"] = False
        else:
            new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            row = {"id": new_id, **snapshot, "方案编号": f"REPA-{new_id:04d}"}
            row.update({"预估造价": "", "status": "待确认", "pending": True, "abnormal": False})
            rows.append(row)
        store.write_records("repair", rows)
