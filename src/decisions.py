"""Read approved values from config/decisions.yaml. Anything not approved raises."""
from pathlib import Path

import yaml

REGISTER = Path(__file__).resolve().parents[1] / "config" / "decisions.yaml"


class DecisionPending(RuntimeError):
    pass


def _load():
    with open(REGISTER, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _entry(key: str):
    node = _load()
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise DecisionPending(f"{key}: not in the register. Add it as pending and ask Nile.")
        node = node[part]
    if not isinstance(node, dict) or "status" not in node:
        raise DecisionPending(f"{key}: not a decision entry.")
    return node


def status(key: str) -> str:
    """The entry's status (approved, pending, confirm, retired); its value is not returned."""
    return str(_entry(key)["status"])


def get(key: str):
    node = _entry(key)
    if node["status"] != "approved":
        raise DecisionPending(f"{key}: status is {node['status']}. Ask Nile; do not default.")
    return node["value"]
