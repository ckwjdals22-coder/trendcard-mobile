from __future__ import annotations
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Article:
    title: str
    link: str
    source: str
    published_at: str
    lang: str = "en"             # en | ko
    summary: str = ""
    source_weight: float = 1.0
    kind: str = "news"           # news | trend
    images: list[str] = field(default_factory=list)
    related_count: int = 0       # 구글뉴스가 묶어준 관련 기사 수
    trend_volume: int = 0
    trend_geos: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Article":
        known = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in known})

    @property
    def published_dt(self) -> datetime:
        try:
            dt = datetime.fromisoformat(self.published_at.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)

    @property
    def is_aggregator(self) -> bool:
        return "news.google.com" in self.link


@dataclass
class Cluster:
    cluster_id: str
    title: str
    lang: str
    articles: list[Article]
    score: float
    score_detail: dict[str, float]
    category: str
    sensitive: bool

    @property
    def outlets(self) -> list[str]:
        seen: list[str] = []
        for a in self.articles:
            if a.kind == "news" and a.source not in seen:
                seen.append(a.source)
        return seen

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "title": self.title,
            "lang": self.lang,
            "articles": [a.to_dict() for a in self.articles],
            "score": self.score,
            "score_detail": self.score_detail,
            "category": self.category,
            "sensitive": self.sensitive,
        }
