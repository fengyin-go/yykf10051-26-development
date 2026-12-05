"""弯沉轴重校正口径：校正表、适用区间与可复核的校正值计算。

校正表只回答“这条原始读数在本表适用区间内应折算出多少”，不修改原始读数。
调用方必须把表名、原始轴重、仪器和校正值一起留存，才能复核结果。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

TABLE_VEHICLE = "本车认证校正表"
TABLE_PROJECT = "项目统一对照表"

# 两张表来源不同，都只覆盖 80～95 的加载轴重区间；
# 本车认证表绑定认证仪器，项目统一对照表是项目级对照口径，不限仪器。
# 校正值 = 原始读数 × 分子 / 分母，用整数比避免浮点尾差。
CORRECTION_TABLES: tuple[dict[str, Any], ...] = (
    {
        "key": "vehicle",
        "name": TABLE_VEHICLE,
        "source": "本车认证",
        "min_axle": 80,
        "max_axle": 95,
        "factor_num": 9,
        "factor_den": 10,
        "instrument": "BEN-01",
        "scope": "经验证的本车认证校正表",
    },
    {
        "key": "project",
        "name": TABLE_PROJECT,
        "source": "项目统一",
        "min_axle": 80,
        "max_axle": 95,
        "factor_num": 31,
        "factor_den": 30,
        "instrument": None,
        "scope": "项目统一对照表",
    },
)

# 项目门槛：校正值大于 30 进入补强，不超过门槛保留观察。
PROJECT_THRESHOLD = 30.0

DEFAULT_INSTRUMENT = "BEN-01"


def parse_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def normalize_number(value: float) -> int | float:
    value = round(float(value), 1)
    return int(value) if abs(value - round(value)) < 1e-9 else value


def corrected_value(raw: float, table: dict[str, Any]) -> int | float:
    result = (
        Decimal(str(raw)) * Decimal(table["factor_num"]) / Decimal(table["factor_den"])
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return normalize_number(float(result))


def disposition_for(value: float | int | None) -> str:
    if value is None:
        return ""
    return "补强" if float(value) > PROJECT_THRESHOLD else "保留观察"


def table_for(key_or_name: str | None) -> dict[str, Any] | None:
    wanted = str(key_or_name or "").strip()
    for table in CORRECTION_TABLES:
        if wanted in (table["key"], table["name"], table["source"]):
            return table
    return None


def requested_table(values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str]:
    """解析动作里指定的校正表。

    返回 (唯一可识别的表, 识别到的全部表名, 原始指定文本)。
    同一次确认指定多张表时由调用方拒绝，绝不为一条方案采纳两个结果。
    """
    raw = values.get("采用校正表") or values.get("校正表") or values.get("table")
    if raw is None:
        return None, [], ""
    if isinstance(raw, (list, tuple, set)):
        pieces = [str(item).strip() for item in raw]
    else:
        text = str(raw).strip()
        for separator in ("，", ",", "、", "/", "|", ";"):
            if separator in text:
                pieces = [part.strip() for part in text.split(separator)]
                break
        else:
            pieces = [text]
    pieces = [piece for piece in pieces if piece]
    names: list[str] = []
    for piece in pieces:
        table = table_for(piece)
        if table is not None and table["name"] not in names:
            names.append(table["name"])
    unique = table_for(names[0]) if len(names) == 1 else None
    return unique, names, "、".join(pieces)


def table_candidates(
    raw: float | None,
    axle: float | None,
    instrument: str | None,
) -> list[dict[str, Any]]:
    """逐表判定是否适用；不适用时给出可核对的原因，绝不跨区间硬套结果。"""
    candidates: list[dict[str, Any]] = []
    for table in CORRECTION_TABLES:
        reason = ""
        if raw is None:
            reason = "原始读数不是有效数值"
        elif axle is None:
            reason = "加载轴重不是有效数值"
        elif not (table["min_axle"] <= axle <= table["max_axle"]):
            reason = (
                f"加载轴重 {normalize_number(axle)} 不在 "
                f"{table['min_axle']}～{table['max_axle']} 适用区间"
            )
        elif table["instrument"] and instrument and str(instrument) != table["instrument"]:
            reason = (
                f"仪器 {instrument} 不是本表认证仪器 {table['instrument']}，不能跨仪器套用"
            )
        applicable = not reason
        result = corrected_value(raw, table) if applicable else None
        candidates.append(
            {
                "key": table["key"],
                "name": table["name"],
                "source": table["source"],
                "scope": table["scope"],
                "min_axle": table["min_axle"],
                "max_axle": table["max_axle"],
                "instrument": table["instrument"],
                "applicable": applicable,
                "result": result,
                "reason": reason,
            }
        )
    return candidates


def candidate_by_key(candidates: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    return next((item for item in candidates if item["key"] == key), None)
