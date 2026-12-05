"""弯沉轴重校正：原始读数、双表核对、门槛处置与养护方案锁定。"""
from __future__ import annotations

import pytest

from app.services import SERVICES
from app.store import store


@pytest.fixture()
def modules(tmp_path, monkeypatch):
    """每个用例一份全新的内存仓库，避免示例数据被其他用例改动。"""
    monkeypatch.setenv("WORKBENCH_DB", str(tmp_path / "correction.sqlite3"))
    from app.store import Store

    fresh = Store()
    monkeypatch.setattr("app.services.base.store", fresh)
    monkeypatch.setattr("app.services.deflection.store", fresh)
    monkeypatch.setattr("app.services.repair.store", fresh)
    return fresh


def new_deflection(store_obj, number: str, raw: str = "30", axle: str = "90", instrument: str = ""):
    service = SERVICES["deflection"]
    values = {"弯沉编号": number, "弯沉数值": raw, "加载轴重": axle}
    if instrument:
        values["仪器"] = instrument
    entry, missing = service.create_entry(values)
    assert not missing
    return entry


def test_raw_reading_kept_and_both_tables_queryable(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D18-R1")
    detail = service.correction_detail(entry["id"])
    assert detail["原始读数"] == "30"
    assert detail["加载轴重"] == "90"
    results = {item["name"]: item for item in detail["候选"]}
    assert results["本车认证校正表"]["applicable"]
    assert results["本车认证校正表"]["result"] == 27
    assert results["项目统一对照表"]["applicable"]
    assert results["项目统一对照表"]["result"] == 31
    assert service.get_entry(entry["id"])["弯沉数值"] == "30"


def test_confirm_requires_single_table_and_records_evidence(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D18-R1")
    result, message = service.run_action(entry["id"], "弯沉确认")
    assert result is None
    assert "指定" in message or "多个" in message

    result, _ = service.run_action(
        entry["id"], "弯沉确认", {"采用校正表": "本车认证校正表"}
    )
    assert result is not None
    assert result["校正值"] == 27
    assert result["原始轴重"] == "90"
    assert result["采用校正表"] == "本车认证校正表"
    assert result["项目门槛"] == 30
    assert result["处置建议"] == "保留观察"
    assert service.get_entry(entry["id"])["弯沉数值"] == "30"


def test_out_of_range_axle_rejected_by_both_tables(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D105", axle="105")
    for table in ("本车认证校正表", "项目统一对照表"):
        result, message = service.run_action(entry["id"], "弯沉确认", {"采用校正表": table})
        assert result is None
        assert "80～95" in message
    result, message = service.run_action(entry["id"], "弯沉确认")
    assert result is None
    assert "不能签发" in message
    assert service.get_entry(entry["id"])["status"] == "草稿"


def test_confirmed_result_feeds_repair_pending_and_disposition(modules):
    service = SERVICES["deflection"]
    repair = SERVICES["repair"]
    entry = new_deflection(modules, "D18-R1")
    result, _ = service.run_action(
        entry["id"], "弯沉确认", {"采用校正表": "本车认证校正表"}
    )
    assert result["处置建议"] == "保留观察"
    plan = next(
        row for row in modules.rows("repair") if row.get("弯沉编号") == "D18-R1"
    )
    assert plan["status"] == "待确认"
    assert plan["处置措施"] == "保留观察"
    assert plan["校正值"] == 27
    assert plan["原始轴重"] == "90"

    confirmed, _ = repair.run_action(plan["id"], "方案确认")
    assert confirmed["status"] == "已确认"
    stored = repair.get_entry(plan["id"])
    assert stored["校正值"] == 27
    assert stored["采用校正表"] == "本车认证校正表"
    assert stored["原始读数"] == "30"
    assert stored["原始轴重"] == "90"


def test_project_table_choice_changes_disposition(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D18-P1")
    result, _ = service.run_action(
        entry["id"], "弯沉确认", {"采用校正表": "项目统一对照表"}
    )
    assert result["校正值"] == 31
    assert result["处置建议"] == "补强"


def test_plan_cannot_confirm_other_table(modules):
    service = SERVICES["deflection"]
    repair = SERVICES["repair"]
    entry = new_deflection(modules, "D18-R1")
    service.run_action(entry["id"], "弯沉确认", {"采用校正表": "本车认证校正表"})
    plan = next(row for row in modules.rows("repair") if row.get("弯沉编号") == "D18-R1")
    result, message = repair.run_action(
        plan["id"], "方案确认", {"采用校正表": "项目统一对照表"}
    )
    assert result is None
    assert "不能改用" in message
    assert repair.get_entry(plan["id"])["status"] == "待确认"


def test_approved_correction_is_frozen_across_new_round(modules):
    service = SERVICES["deflection"]
    repair = SERVICES["repair"]
    entry = new_deflection(modules, "D18-R1")
    service.run_action(entry["id"], "弯沉确认", {"采用校正表": "本车认证校正表"})
    plan = next(row for row in modules.rows("repair") if row.get("弯沉编号") == "D18-R1")
    repair.run_action(plan["id"], "方案确认")

    result, message = service.run_action(
        entry["id"], "弯沉确认", {"采用校正表": "项目统一对照表"}
    )
    assert result is None
    assert "不能因换表而改变" in message
    result, message = service.run_action(entry["id"], "撤回记录")
    assert result is None

    original = service.get_entry(entry["id"])
    assert original["校正值"] == 27
    assert original["采用校正表"] == "本车认证校正表"
    assert original["原始读数"] == "30"

    second = new_deflection(modules, "D18-R2")
    service.run_action(second["id"], "弯沉确认", {"采用校正表": "项目统一对照表"})
    assert service.get_entry(entry["id"])["校正值"] == 27
    assert service.get_entry(entry["id"])["采用校正表"] == "本车认证校正表"
    assert repair.get_entry(plan["id"])["校正值"] == 27


def test_instrument_mismatch_blocks_vehicle_table(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D18-X1", instrument="BEN-02")
    detail = service.correction_detail(entry["id"])
    vehicle = next(item for item in detail["候选"] if item["name"] == "本车认证校正表")
    assert not vehicle["applicable"]
    assert "不能跨仪器" in vehicle["reason"]
    result, message = service.run_action(
        entry["id"], "弯沉确认", {"采用校正表": "本车认证校正表"}
    )
    assert result is None
    assert "不能跨仪器" in message


def test_one_confirmation_cannot_take_both_tables(modules):
    service = SERVICES["deflection"]
    entry = new_deflection(modules, "D18-C1")
    result, message = service.run_action(
        entry["id"],
        "弯沉确认",
        {"采用校正表": ["本车认证校正表", "项目统一对照表"]},
    )
    assert result is None
    assert "只能采用一张校正表" in message
    assert service.get_entry(entry["id"])["status"] == "草稿"

    repair = SERVICES["repair"]
    good = new_deflection(modules, "D18-C2")
    service.run_action(good["id"], "弯沉确认", {"采用校正表": "本车认证校正表"})
    plan = next(row for row in modules.rows("repair") if row.get("弯沉编号") == "D18-C2")
    second, message = repair.run_action(
        plan["id"],
        "方案确认",
        {"采用校正表": "本车认证校正表、项目统一对照表"},
    )
    assert second is None
    assert "只能采用一张校正表" in message
    assert repair.get_entry(plan["id"])["status"] == "待确认"

    stored = repair.get_entry(plan["id"])
    assert stored["status"] == "待确认"
    assert not stored.get("方案锁定")


def test_seeded_repair_plan_blocks_second_disposition(modules):
    service = SERVICES["deflection"]
    repair = SERVICES["repair"]
    entry = new_deflection(modules, "D18-C3")
    service.run_action(entry["id"], "弯沉确认", {"采用校正表": "项目统一对照表"})
    plan = next(row for row in modules.rows("repair") if row.get("弯沉编号") == "D18-C3")
    assert plan["处置措施"] == "补强"
    first, _ = repair.run_action(plan["id"], "方案确认")
    assert first is not None

    duplicate = {
        "id": 99,
        "方案编号": "REPA-0099",
        "病害类型": "弯沉处置",
        "处置措施": "保留观察",
        "弯沉编号": "D18-C3",
        "status": "待确认",
        "pending": True,
        "abnormal": False,
    }
    rows = list(modules.rows("repair"))
    rows.append(duplicate)
    modules.write_records("repair", rows)
    second, message = repair.run_action(99, "方案确认")
    assert second is None
    assert "不能对同点再签发第二个处置" in message
    assert repair.get_entry(99)["status"] == "待确认"


def test_create_ignores_supplied_correction_result(modules):
    service = SERVICES["deflection"]
    entry, missing = service.create_entry(
        {
            "弯沉编号": "D18-C4",
            "弯沉数值": "30",
            "加载轴重": "90",
            "采用校正表": "项目统一对照表",
            "校正值": "31",
            "处置建议": "补强",
        }
    )
    assert not missing
    assert entry["弯沉数值"] == "30"
    assert entry["加载轴重"] == "90"
    assert entry["原始读数"] == "30"
    assert entry.get("采用校正表") is None
    assert entry.get("校正值") is None
    assert entry["status"] == "草稿"
    assert service.get_entry(entry["id"])["原始读数"] == "30"

    assert service.run_action(entry["id"], "弯沉确认")[0] is None
