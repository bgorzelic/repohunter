"""Reduce an operator-supplied dependency audit to aggregate counts offline."""
import hashlib
import json
from pathlib import Path


def audit_summary(path: Path) -> dict:
    if not path.is_file() or path.stat().st_size > 10_000_000:
        raise ValueError("Expected an audit JSON file under 10 MB")
    raw = path.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or "error" in data:
        raise ValueError("Unsupported audit")
    result = {"sha256": hashlib.sha256(raw).hexdigest()}
    if data.get("auditReportVersion") == 2 and isinstance(data.get("vulnerabilities"), dict):
        counts = {key: 0 for key in ("critical", "high", "moderate", "low", "info")}
        for entry in data["vulnerabilities"].values():
            if not isinstance(entry, dict) or entry.get("severity") not in counts:
                raise ValueError("Unknown severity")
            counts[entry["severity"]] += 1
        if data.get("metadata", {}).get("vulnerabilities", {}).get("total") != sum(counts.values()):
            raise ValueError("Inconsistent audit totals")
        return dict(result, source="npm audit v2", affected=sum(counts.values()), severity=counts)
    if isinstance(data.get("dependencies"), list):
        checked = affected = skipped = 0
        for dependency in data["dependencies"]:
            if not isinstance(dependency, dict) or not isinstance(dependency.get("name"), str):
                raise ValueError("Invalid package record")
            if dependency.get("skip_reason"):
                skipped += 1
                continue
            records = dependency.get("vulns")
            if not isinstance(records, list) or not all(isinstance(v, dict) and v.get("id") for v in records):
                raise ValueError("Invalid vulnerability list")
            checked += 1
            affected += int(bool(records))
        if checked:
            return dict(result, source="pip-audit", checked=checked, affected=affected, skipped=skipped)
    raise ValueError("Unsupported audit")
