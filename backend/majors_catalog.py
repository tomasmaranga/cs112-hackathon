"""Catalog of pre-defined major requirement templates."""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MAJORS_DIR = os.path.join(_HERE, "majors")


def list_majors(majors_dir=None):
    """Return metadata list [{id, name, program_code, catalog_year}] sorted by name."""
    target_dir = majors_dir or DEFAULT_MAJORS_DIR
    if not os.path.isdir(target_dir):
        return []
    majors = []
    for fname in sorted(os.listdir(target_dir)):
        if not fname.endswith(".json"):
            continue
        path = os.path.join(target_dir, fname)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            majors.append(
                {
                    "id": data.get("id") or fname[:-5],
                    "name": data.get("name") or fname[:-5],
                    "program_code": data.get("program_code") or "",
                    "catalog_year": data.get("catalog_year") or "",
                    "institution": data.get("institution") or "Tufts University",
                }
            )
        except Exception:
            continue
    return majors


def load_major(major_id, majors_dir=None):
    """Load a major requirements template by id, or None if not found."""
    if not major_id:
        return None
    target_dir = majors_dir or DEFAULT_MAJORS_DIR
    safe_id = os.path.basename(major_id.strip())
    path = os.path.join(target_dir, f"{safe_id}.json")
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)
