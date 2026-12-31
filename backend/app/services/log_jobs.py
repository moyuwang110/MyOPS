"""Per-user log analysis jobs. Persist only the request and rendered report."""
import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import JSON, ForeignKey, String, delete, select, update
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import AsyncSessionLocal, Base
from app.core.exceptions import BizError
from app.core.timeutil import utcnow, to_iso
from app.models.auth import User
from app.services import log_ai_service

logger = logging.getLogger(__name__)
LIMIT = 30
TIMEOUT = 240


class LogJob(Base):
    __tablename__ = "log_ai_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    started: Mapped[datetime] = mapped_column(default=utcnow)
    finished: Mapped[datetime | None]
    stage: Mapped[str] = mapped_column(String(24), default="queued")
    params: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str] = mapped_column(String(400), default="")


def describe(job, full=False):
    now = utcnow()
    elapsed = max(0, int(((job.finished or now) - job.started).total_seconds()))
    expired = job.finished is None and elapsed > TIMEOUT + 15
    data = dict(id=job.id, params=job.params, started=to_iso(job.started),
                stage="failed" if expired else job.stage, elapsed=elapsed,
                error="分析已中断，请重新分析。" if expired else job.error)
    if full:
        data["result"] = job.result
    return data


async def create(db, uid, params):
    await db.scalar(select(User.id).where(User.id == uid).with_for_update())
    active = await db.scalar(select(LogJob).where(
        LogJob.owner == uid, LogJob.finished.is_(None),
        LogJob.started >= utcnow() - timedelta(seconds=TIMEOUT + 15)))
    if active:
        raise BizError("已有分析正在运行，请在分析历史中查看。", http_status=409)
    job = LogJob(owner=uid, params=params)
    db.add(job)
    await db.flush()
    old = list(await db.scalars(select(LogJob.id).where(
        LogJob.owner == uid).order_by(LogJob.id.desc()).offset(LIMIT)))
    if old:
        await db.execute(delete(LogJob).where(LogJob.id.in_(old)))
    data = describe(job)
    await db.commit()
    return data


def reason(exc):
    text = str(exc)
    if isinstance(exc, TimeoutError):
        return "分析超时，请缩小时间范围后重试。"
    if isinstance(exc, log_ai_service.LLMParserError):
        return "模型返回的报告格式无效，自动修复未成功，请重试。"
    if isinstance(exc, BizError):
        if exc.code == "no_logs":
            return exc.message
        hints = []
        for part in text.split(" | "):
            label = next((s for s in ("deepseek","minimax","openai","ollama","qwen")
                          if s in part.lower()), "")
            if "402" in part or "用量上限" in part:
                hint = "额度已用尽，请检查账户用量"
            elif "返回为空" in part:
                hint = "模型返回为空，请稍后重试"
            elif "429" in part:
                hint = "请求过于频繁，请稍后重试"
            elif "401" in part or "403" in part:
                hint = "鉴权失败，请检查访问凭据"
            elif "未配置" in part or "未启用" in part:
                hint = "服务未配置或未启用，请联系管理员"
            elif "超时" in part or "timeout" in part.lower():
                hint = "请求超时，请稍后重试"
            else:
                hint = "上游服务请求失败，请检查服务状态"
            hints.append((label + " · " if label else "") + hint)
        return "；".join(dict.fromkeys(hints))[:390]
    return "分析异常，请按任务编号联系管理员排查。"


async def execute(job_id, params):
    async def save(**fields):
        async with AsyncSessionLocal() as session:
            await session.execute(update(LogJob).where(LogJob.id == job_id).values(**fields))
            await session.commit()

    async def progress(stage):
        await save(stage=stage)

    try:
        async with asyncio.timeout(TIMEOUT):
            await progress("fetch")
            async with AsyncSessionLocal() as db:
                result = await log_ai_service.analyze_logs(db, **params, progress=progress)
    except Exception as exc:
        logger.warning("log analysis job %s failed: %s", job_id, type(exc).__name__)
        await save(stage="failed", error=reason(exc), finished=utcnow())
    else:
        await save(stage="done", result=result, finished=utcnow())
