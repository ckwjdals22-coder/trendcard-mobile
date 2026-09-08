from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any

@dataclass
class Article:
    title: str
    link: str
    source: str
    region: str
    published_at: str
    summary: str = ""
    source_weight: float = 1.0
    kind: str = "news"           # news | trend
    trend_volume: int = 0
    trend_change_pct: float = 0.0
    active: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Article":
        return cls(**d)

    @property
    def published_dt(self) -> datetime:
        try:
            dt = datetime.fromisoformat(self.published_at.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)

@dataclass
class TrendCluster:
    cluster_id: str
    title: str
    articles: list[Article]
    score: float
    score_detail: dict[str, float]
    category: str
    risk_level: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "title": self.title,
            "articles": [a.to_dict() for a in self.articles],
            "score": self.score,
            "score_detail": self.score_detail,
            "category": self.category,
            "risk_level": self.risk_level,
        }
