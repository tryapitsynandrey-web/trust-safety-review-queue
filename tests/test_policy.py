from pathlib import Path

import pytest
import yaml

from triagedesk.policy import PolicyError, load_policy

BUNDLED = Path(__file__).resolve().parents[1] / "src/triagedesk/policy/versions/v1.yaml"


def _write(tmp_path: Path, mutate: dict[str, object]) -> Path:
    data = yaml.safe_load(BUNDLED.read_text())
    data.update(mutate)
    path = tmp_path / "p.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_bundled_policy_loads() -> None:
    p = load_policy()
    assert p.version == "v1"
    assert p.clause("TH-1").severity == 4
    with pytest.raises(KeyError):
        p.clause("XX-9")


def test_duplicate_clause_ids_are_rejected(tmp_path: Path) -> None:
    clauses = yaml.safe_load(BUNDLED.read_text())["clauses"]
    clauses[1]["id"] = clauses[0]["id"]
    with pytest.raises(PolicyError, match="unique"):
        load_policy(_write(tmp_path, {"clauses": clauses}))


def test_unknown_signal_attribute_is_rejected(tmp_path: Path) -> None:
    clauses = yaml.safe_load(BUNDLED.read_text())["clauses"]
    clauses[0]["attribute"] = "spam"
    with pytest.raises(PolicyError, match="unknown signal"):
        load_policy(_write(tmp_path, {"clauses": clauses}))


@pytest.mark.parametrize(
    "when",
    [
        {"max_signal": 0.1},  # no severity bound
        {"max_severity": 3, "max_signal": 0.1},  # can reach high severity
        {"max_severity": 0},  # no signal bound
        {"max_severity": 0, "max_signal": 0.6},  # signal bound above the threshold
    ],
)
def test_unsafe_auto_close_rules_are_rejected(tmp_path: Path, when: dict[str, object]) -> None:
    rules = [{"name": "close", "route": "auto_close", "when": when}]
    with pytest.raises(PolicyError, match="auto-close"):
        load_policy(_write(tmp_path, {"rules": rules}))


def test_missing_sla_target_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="SLA"):
        load_policy(_write(tmp_path, {"sla_hours": {"urgent": 4, "standard": 24}}))


def test_extra_fields_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(PolicyError):
        load_policy(_write(tmp_path, {"owner": "someone"}))


def test_missing_policy_file_is_a_policy_error(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="cannot read policy file"):
        load_policy(tmp_path / "nope.yaml")


def test_dumped_policy_loads_back_unchanged(tmp_path: Path) -> None:
    policy = load_policy()
    path = tmp_path / "policy.json"
    path.write_text(policy.model_dump_json())
    assert load_policy(path) == policy
