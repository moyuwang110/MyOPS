"""告警处理状态机变更日志（审计留痕）。"""
from __future__ import annotations

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class AlertStateLog(Base, TimestampMixin):
    """一次告警处理状态变更：谁、何时、从什么状态到什么状态、为什么。

    - user 来源：值班人员主动操作（认领 / 放弃认领 / 忽略 / 复盘）
    - system 来源：平台自动推进（分析成功、生成处置计划、恢复同步、告警重开）
    """

    __tablename__ = "alert_state_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(
        ForeignKey("alerts.id", ondelete="CASCADE"), index=True
    )
    from_state: Mapped[str] = mapped_column(String(24), default="")
    to_state: Mapped[str] = mapped_column(String(24), default="", index=True)
    # 动作标识：claim / release / ignore / review / analysis_success /
    #          remediation / recovered / manual_resolve / reopened
    action: Mapped[str] = mapped_column(String(32), default="")
    # 操作者：用户名或 "system"
    operator: Mapped[str] = mapped_column(String(64), default="system")
    # user / system
    source: Mapped[str] = mapped_column(String(16), default="user")
    reason: Mapped[str] = mapped_column(Text, default="")
