import json


REPORT_SECTIONS = {
    "profit": {"manager": {"profit"}, "chief": {"profit"}},
    "brand_sales": {"manager": {"brand"}, "chief": {"profit", "zic", "other"}},
    "debt": {"manager": {"debt"}, "chief": {"debt"}},
    "cycle": {"manager": {"cycle"}, "chief": {"cycle"}},
    "communications": {"manager": {"communications"}, "chief": set()},
    "timesheet": {"manager": {"timesheet"}, "chief": {"timesheet"}},
}


def stale_sections(calculation) -> set[str]:
    try:
        value = json.loads(getattr(calculation, "stale_sections_json", "[]") or "[]")
    except (TypeError, json.JSONDecodeError):
        return set()
    return {item for item in value if isinstance(item, str)} if isinstance(value, list) else set()


def mark_report_stale(calculation, report_type: str) -> set[str]:
    snapshot = json.loads(calculation.snapshot_json or "{}")
    role = snapshot.get("report_type", "manager")
    sections = REPORT_SECTIONS.get(report_type, {}).get(role, set())
    marked = stale_sections(calculation) | sections
    calculation.stale_sections_json = json.dumps(sorted(marked), ensure_ascii=False)
    return sections


def changed_sections(old_snapshot: dict, fresh_snapshot: dict, report_types: set[str]) -> set[str]:
    affected = affected_sections(old_snapshot, report_types)
    manual_adjusted = {item.get("section_code") for item in old_snapshot.get("manual_adjustments", [])}
    debt = old_snapshot.get("debt", {})
    if debt.get("corrections") or debt.get("adjustment_total") is not None:
        manual_adjusted.add("debt")
    changed = set()
    for section in affected:
        old = _comparable_section(old_snapshot.get(section, {}), section, section in manual_adjusted)
        new = _comparable_section(fresh_snapshot.get(section, {}), section, section in manual_adjusted)
        if old != new:
            changed.add(section)
    return changed


def affected_sections(snapshot: dict, report_types: set[str]) -> set[str]:
    role = snapshot.get("report_type", "manager")
    return set().union(*(REPORT_SECTIONS.get(kind, {}).get(role, set()) for kind in report_types))


def _comparable_section(value, section: str, has_manual_adjustment: bool):
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            if key == "comment":
                continue
            if section == "debt" and has_manual_adjustment and key in {
                "total", "responsibility", "ratio", "original_total", "adjustment_total", "corrections",
            }:
                continue
            result[key] = _comparable_section(child, section, has_manual_adjustment)
        return result
    if isinstance(value, list):
        return [_comparable_section(item, section, has_manual_adjustment) for item in value]
    return value


def flatten_for_preview(value, prefix="") -> dict[str, str]:
    result = {}
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix} / {key}" if prefix else str(key)
            result.update(flatten_for_preview(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value, 1):
            path = f"{prefix} #{index}" if prefix else f"#{index}"
            result.update(flatten_for_preview(child, path))
    else:
        result[prefix] = "—" if value is None else str(value)
    return result


def section_preview(old_snapshot: dict, fresh_snapshot: dict, section: str) -> list[dict[str, str]]:
    old = flatten_for_preview(old_snapshot.get(section, {}))
    new = flatten_for_preview(fresh_snapshot.get(section, {}))
    old = {key: value for key, value in old.items() if not key.endswith("/ comment")}
    new = {key: value for key, value in new.items() if not key.endswith("/ comment")}
    keys = sorted(old.keys() | new.keys())
    changes = [
        {"field": key, "old": old.get(key, "—"), "new": new.get(key, "—")}
        for key in keys
        if old.get(key, "—") != new.get(key, "—")
    ]
    return changes[:40]
