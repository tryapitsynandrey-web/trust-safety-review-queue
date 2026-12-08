"""Policy as code: a pydantic contract for the YAML, plus consistency checks."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from triagedesk.data import ATTRIBUTES

type Route = Literal["auto_close", "standard", "urgent", "specialist"]
type Action = Literal["remove", "label", "no_action"]

HIGH_SEVERITY = 3


class PolicyError(ValueError):
    """The policy file is invalid or internally inconsistent."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Clause(_Frozen):
    id: str
    title: str
    attribute: str
    severity: int = Field(ge=1, le=4)
    action: Literal["remove", "label"]


class Conditions(_Frozen):
    min_severity: int | None = Field(default=None, ge=0, le=4)
    max_severity: int | None = Field(default=None, ge=0, le=4)
    max_signal: float | None = Field(default=None, ge=0, le=1)
    min_reports: int | None = Field(default=None, ge=1)
    max_reports: int | None = Field(default=None, ge=1)

    def holds(self, severity: int, signal: float, reports: int) -> bool:
        return (
            (self.min_severity is None or severity >= self.min_severity)
            and (self.max_severity is None or severity <= self.max_severity)
            and (self.max_signal is None or signal <= self.max_signal)
            and (self.min_reports is None or reports >= self.min_reports)
            and (self.max_reports is None or reports <= self.max_reports)
        )


class Rule(_Frozen):
    name: str
    route: Route
    when: Conditions


class Policy(_Frozen):
    version: str
    effective: str
    signal_threshold: float = Field(gt=0, lt=1)
    clauses: tuple[Clause, ...]
    rules: tuple[Rule, ...]
    sla_hours: dict[Literal["urgent", "specialist", "standard"], float]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [c.id for c in self.clauses]
        if len(set(ids)) != len(ids):
            raise ValueError("clause ids must be unique")
        attrs = [c.attribute for c in self.clauses]
        if len(set(attrs)) != len(attrs):
            raise ValueError("each signal attribute may back only one clause")
        if unknown := set(attrs) - set(ATTRIBUTES):
            raise ValueError(f"unknown signal attributes: {sorted(unknown)}")
        for rule in self.rules:
            if rule.route != "auto_close":
                continue
            w = rule.when
            # an auto-close rule must not be able to match an item with any clause signal
            # at threshold, and so never a high-severity one
            if w.max_severity is None or w.max_severity >= HIGH_SEVERITY:
                raise ValueError(f"auto-close rule '{rule.name}' can match high-severity items")
            if w.max_signal is None or w.max_signal >= self.signal_threshold:
                raise ValueError(
                    f"auto-close rule '{rule.name}' needs max_signal below the signal threshold"
                )
        if missing := {"urgent", "specialist", "standard"} - set(self.sla_hours):
            raise ValueError(f"missing SLA targets for {sorted(missing)}")
        return self

    def clause(self, clause_id: str) -> Clause:
        for c in self.clauses:
            if c.id == clause_id:
                return c
        raise KeyError(f"clause {clause_id} is not in policy {self.version}")


def load_policy(path: Path | None = None) -> Policy:
    """Load a policy file; with no path, the bundled v1."""
    if path is None:
        text = resources.files("triagedesk.policy").joinpath("versions/v1.yaml").read_text("utf-8")
    else:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise PolicyError(f"cannot read policy file {path}: {exc.strerror}") from exc
    try:
        return Policy.model_validate(yaml.safe_load(text))
    except (ValidationError, yaml.YAMLError) as exc:
        raise PolicyError(str(exc)) from exc
