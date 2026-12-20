"""Group authorized source references for one encounter without persisting media."""
import json
import sys


def group(data):
    if data.get("processing_approved") is not True:
        raise ValueError("Processing approval required")
    keys = ("session", "scope", "audience")
    fields = ("id", "moment", "kind", "reference", "role", "language")
    if not all(isinstance(data.get(k), str) and data[k].strip() for k in keys):
        raise ValueError("Missing session boundary")
    if not isinstance(data.get("sources"), list) or not data["sources"]:
        raise ValueError("No references")
    seen, moments = {}, {}
    for s in data["sources"]:
        if s.get("approved") is not True or s.get("audience") != data["audience"]:
            raise ValueError("Separate restricted sources before processing")
        if not all(isinstance(s.get(k), str) and s[k].strip() for k in fields):
            raise ValueError("Incomplete reference")
        ref = {k: s[k] for k in fields}
        key = (ref["moment"], ref["id"])
        if key in seen:
            if seen[key] != ref:
                raise ValueError("Resolve conflicting source metadata")
            continue
        seen[key] = ref
        moments.setdefault(ref["moment"], []).append(ref)
    return {**{k: data[k] for k in keys}, "status": "draft", "moments": moments,
            "missing_reflections": [role for role in ("Community Partner", "Solutions Engineer")
                                    if not any(r["kind"] == "reflection" and r["role"] == role
                                               for r in seen.values())]}


if __name__ == "__main__":
    try:
        output = group(json.load(sys.stdin))
    except (ValueError, TypeError, AttributeError):
        sys.exit("Stopped. Check approval, audience, source references and conflicts.")
    print(json.dumps(output, ensure_ascii=False, indent=2))
