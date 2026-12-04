"""Which original publishers' recipes may be displayed (ADR-042, docs/SOURCE_RIGHTS.md).

Aggregators such as Tiny Plates permit displaying what their API returns, but they don't hold the
original publishers' rights. So a recipe from an aggregator is shown only when its source domain is
on a reviewed allowlist with recorded evidence (licence, conditions, attribution). Everything else
is left out: unknown is treated as not permitted. Known-prohibited domains are recorded too, so a
later edit can't allow them by accident without removing the block record first.

The default policy is the reviewed `source_policy.json` next to this file; SKH_SOURCE_POLICY can
point at another file (operator configuration, never a request value).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

DEFAULT_PATH = Path(__file__).with_name("source_policy.json")


@dataclass(frozen=True)
class SourceRecord:
    domain: str
    status: str                       # "allow" | "block"
    publisher: Optional[str] = None
    language: Optional[str] = None    # language the publisher's recipes are written in
    license: Optional[str] = None
    license_url: Optional[str] = None
    conditions: Optional[str] = None
    attribution: Optional[str] = None
    evidence_url: Optional[str] = None
    verified_on: Optional[str] = None
    reason: Optional[str] = None


def domain_of(url: Optional[str]) -> Optional[str]:
    """Lower-case host without a leading 'www.', only for http(s) URLs."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    return host[4:] if host.startswith("www.") else host


class SourcePolicy:
    def __init__(self, records: list[SourceRecord]):
        self._by_domain: dict[str, SourceRecord] = {}
        for r in records:
            if r.status not in ("allow", "block"):
                raise ValueError(f"source policy: {r.domain}: status must be allow or block")
            if r.domain in self._by_domain:
                raise ValueError(f"source policy: {r.domain} listed twice")
            if r.status == "allow" and not (r.license and r.evidence_url and r.verified_on and r.attribution):
                raise ValueError(f"source policy: {r.domain}: an allowed source needs licence, evidence, date and attribution")
            self._by_domain[r.domain] = r

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "SourcePolicy":
        raw = json.loads(Path(path or os.environ.get("SKH_SOURCE_POLICY") or DEFAULT_PATH).read_text(encoding="utf-8"))
        fields = set(SourceRecord.__dataclass_fields__)
        return cls([SourceRecord(**{k: v for k, v in s.items() if k in fields}) for s in raw["sources"]])

    def record_for(self, url: Optional[str]) -> Optional[SourceRecord]:
        """The allow record for this URL's exact domain, or None (blocked, unknown or not a web URL).
        Subdomains don't inherit: cuisine.example.com is not example.com."""
        rec = self._by_domain.get(domain_of(url) or "")
        return rec if rec is not None and rec.status == "allow" else None

    def is_blocked(self, url: Optional[str]) -> bool:
        rec = self._by_domain.get(domain_of(url) or "")
        return rec is not None and rec.status == "block"

    @property
    def allowed_languages(self) -> list[str]:
        return sorted({r.language for r in self._by_domain.values() if r.status == "allow" and r.language})

    @property
    def allowed_domains(self) -> list[str]:
        return sorted(d for d, r in self._by_domain.items() if r.status == "allow")
