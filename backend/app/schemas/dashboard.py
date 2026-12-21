from datetime import date, datetime

from pydantic import BaseModel


class TrendPoint(BaseModel):
    day: date
    count: int


class SourceDistribution(BaseModel):
    source_id: str
    source_name: str
    count: int


class QualityMetrics(BaseModel):
    duplicate_rate: float
    empty_content_ratio: float
    format_error_count: int
    avg_latency_seconds: float | None
    review_completion_rate: float


class DashboardSummary(BaseModel):
    source_count: int
    healthy_source_count: int
    task_count: int
    run_success_count: int
    run_failed_count: int
    run_running_count: int
    document_count: int
    pending_review_count: int
    last_sync_time: datetime | None
    ingestion_trend: list[TrendPoint]
    source_distribution: list[SourceDistribution]
    quality: QualityMetrics
