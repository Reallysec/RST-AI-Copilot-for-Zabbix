# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Pydantic request/response models for the gateway API.

These live in a dedicated module — deliberately kept as plaintext Python —
so that `main.py` can be Cython-compiled (see `_cython_build.py`) without
compiling Pydantic model classes. FastAPI introspects these models heavily
to build request validation; keeping them as ordinary Python classes is the
safe, low-risk choice. They carry no license-enforcement logic, so there is
nothing here worth obfuscating.
"""

import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class GenerateRequest(BaseModel):
    question: str
    index: str
    conversation_id: str | None = None
    time_range: str | None = None  # "1h" | "6h" | "24h" | "7d" — UI time window
    host: str | None = None        # optional host drill-down within the group
    tag: str | None = None         # optional tag filter ("tag" or "tag:value")
    # 「深度思考」开关：on → 充分推理，off → 不推理，不传 → 不动（llm_reasoning.from_request）。
    reasoning: Literal["on", "off"] | None = None


class GenerateResponse(BaseModel):
    dsl: dict | None
    explanation: str
    confidence: str
    confidence_reason: str | None = None
    prompt_version: str
    conversation_id: str | None = None


class ExecuteRequest(BaseModel):
    index: str
    dsl: dict
    time_range: str | None = None  # injected as time_from for time-series methods
    host: str | None = None        # scope to a single host (injects hostids)
    tag: str | None = None         # tag filter ("tag" or "tag:value")
    # Absolute UI window (ISO-8601 or unix seconds); wins over time_range.
    since: str | int | None = None
    until: str | int | None = None
    # The question this call answers — a successful run is remembered as a
    # few-shot example (solutions.py). Optional: without it nothing is recorded.
    question: str | None = None


class KibanaLinkRequest(BaseModel):
    index: str
    dsl: dict


class ExplainLogRequest(BaseModel):
    index: str | None = None
    doc: dict


class InvestigateRequest(BaseModel):
    index: str
    alert: dict
    window_minutes: int = 30


class FieldDictRequest(BaseModel):
    index: str
    # Optional server-side search over item key_/name — pushed down to Zabbix so
    # it covers the whole group, not just the first N keys returned.
    q: str | None = None


class FeedbackRequest(BaseModel):
    question: str = Field(max_length=8000)
    index: str = Field(max_length=512)
    dsl: dict | None = None
    correct: bool
    comment: str | None = Field(default=None, max_length=4000)
    suggested_dsl: dict | None = None
    prompt_version: str | None = Field(default=None, max_length=128)
    dsl_was_edited: bool | None = None

    @field_validator("dsl", "suggested_dsl")
    @classmethod
    def _small(cls, v: dict | None) -> dict | None:
        if v is not None and len(json.dumps(v)) > 16_000:
            raise ValueError("too large")
        return v


class ActivateRequest(BaseModel):
    license_key: str
    # Version of LICENSE-COMMERCIAL.md the administrator was shown and agreed to.
    accepted_terms: str | None = Field(default=None, max_length=16)


class DetectionRuleRequest(BaseModel):
    index: str
    question: str
    rule_type_hint: str | None = None


class TriggerCreateRequest(BaseModel):
    index: str
    rule: dict
    hosts: list[str] | None = None


class AckRequest(BaseModel):
    eventids: list[str]
    close: bool = False
    message: str | None = None


class TriageBatchRequest(BaseModel):
    alerts: list[dict] | None = None
    index: str | None = None
    # Every host group the caller may see (RST_INDEX_WHITELIST), instead of one
    # `index`: a storm spanning core + access groups collapses to its root.
    all_groups: bool = False
    query: dict | None = None
    window_minutes: int = 60
    max_alerts: int = 100
    max_clusters_to_llm: int = 30


class IncidentReportRequest(BaseModel):
    index: str
    alert: dict | None = None
    alert_id: str | None = None
    investigation: dict | None = None
    window_minutes: int = 30
    include_evidence: bool = True
    evidence_limit: int = 10


class LLMProvidersSaveRequest(BaseModel):
    providers: list[dict]


class ReportRequest(BaseModel):
    period: str = "daily"  # daily | weekly | monthly
