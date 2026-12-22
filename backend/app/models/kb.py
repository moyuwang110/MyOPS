"""统一知识库模型：整合 AI 报告、人工复盘、Runbook、告警模式等知识来源。

设计要点：
- 一张 kb_items 主表 + kb_versions 版本表，多来源通过 source_type/source_id 区分；
- 检索维度字段（症状/主机/服务/错误特征）冗余成列并建索引，保证多维检索 <200ms；
- 内容用 JSON 存结构化结论（根因/处置/预防/最终处理结果）；
- 状态机 draft → approved → archived，人工审核后才参与告警自动匹配。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

# 知识来源类型
KB_SOURCE_AI_REPORT = "ai_report"
KB_SOURCE_REVIEW = "review"
KB_SOURCE_RUNBOOK = "runbook"
KB_SOURCE_PATTERN = "pattern"
KB_SOURCE_MANUAL = "manual"
KB_SOURCE_TYPES = {
    KB_SOURCE_AI_REPORT, KB_SOURCE_REVIEW, KB_SOURCE_RUNBOOK,
    KB_SOURCE_PATTERN, KB_SOURCE_MANUAL,
}
KB_SOURCE_LABELS = {
    KB_SOURCE_AI_REPORT: "AI 报告",
    KB_SOURCE_REVIEW: "人工复盘",
    KB_SOURCE_RUNBOOK: "Runbook",
    KB_SOURCE_PATTERN: "告警模式",
    KB_SOURCE_MANUAL: "手动录入",
}

# 审核状态
KB_STATUS_DRAFT = "draft"
KB_STATUS_APPROVED = "approved"
KB_STATUS_ARCHIVED = "archived"
KB_STATUSES = {KB_STATUS_DRAFT, KB_STATUS_APPROVED, KB_STATUS_ARCHIVED}
KB_STATUS_LABELS = {
    KB_STATUS_DRAFT: "待审核",
    KB_STATUS_APPROVED: "已审核",
    KB_STATUS_ARCHIVED: "已归档",
}


class KbItem(Base, TimestampMixin):
    """知识条目：一条可检索、可审核、可版本化的运维经验。"""

    __tablename__ = "kb_items"
    __table_args__ = (
        UniqueConstraint("source_type", "source_id", name="uq_kb_source"),
        Index("ix_kb_status_source", "status", "source_type"),
        Index("ix_kb_host", "host"),
        Index("ix_kb_service", "service"),
        Index("ix_kb_error_signature", "error_signature"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # ---------- 来源 ----------
    source_type: Mapped[str] = mapped_column(String(24), index=True)
    # 原记录标识：report id / 告警 event_id / runbook id / 模式指纹 / 手动为空
    source_id: Mapped[str] = mapped_column(String(128), default="")
    source_title: Mapped[str] = mapped_column(String(512), default="")

    # ---------- 标题与检索维度 ----------
    title: Mapped[str] = mapped_column(String(512), default="", index=True)
    # 症状描述与关键词（空格分隔，用于全文 LIKE 检索）
    symptom: Mapped[str] = mapped_column(Text, default="")
    # 关联主机（告警主机名 / 资产名）
    host: Mapped[str] = mapped_column(String(256), default="")
    # 业务系统 / 服务名
    service: Mapped[str] = mapped_column(String(128), default="")
    # 错误特征：错误码、异常关键字（如 "Connection refused"、"OOM"、告警触发器名）
    error_signature: Mapped[str] = mapped_column(String(512), default="")

    # ---------- 结构化内容 ----------
    # {root_cause, resolution, prevention, resolution_steps, outcome, ...}
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    # ---------- 审核与版本 ----------
    status: Mapped[str] = mapped_column(String(16), default=KB_STATUS_DRAFT, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # 编辑说明（最近一次）
    change_note: Mapped[str] = mapped_column(String(255), default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    approved_by: Mapped[str] = mapped_column(String(64), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # ---------- 匹配统计 ----------
    match_count: Mapped[int] = mapped_column(Integer, default=0)
    last_matched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class KbVersion(Base, TimestampMixin):
    """知识版本快照：每次编辑保存一份完整快照，可追溯。"""

    __tablename__ = "kb_versions"
    __table_args__ = (
        UniqueConstraint("kb_id", "version", name="uq_kb_version"),
        Index("ix_kb_ver_kb", "kb_id", "version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kb_id: Mapped[int] = mapped_column(Integer, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

    title: Mapped[str] = mapped_column(String(512), default="")
    symptom: Mapped[str] = mapped_column(Text, default="")
    host: Mapped[str] = mapped_column(String(256), default="")
    service: Mapped[str] = mapped_column(String(128), default="")
    error_signature: Mapped[str] = mapped_column(String(512), default="")
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    change_note: Mapped[str] = mapped_column(String(255), default="")
    operator: Mapped[str] = mapped_column(String(64), default="system")
