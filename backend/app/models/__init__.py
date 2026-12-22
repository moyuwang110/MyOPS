"""ORM 模型聚合导入。"""
from app.models.agent import Agent
from app.models.alert import Alert
from app.models.alert_state import AlertStateLog
from app.models.auth import RevokedToken
from app.models.config import IntegrationConfig, SystemSetting
from app.models.constants import (
    ALERT_PROBLEM,
    ALERT_RESOLVED,
    ANALYSIS_FAILED,
    ANALYSIS_PENDING,
    ANALYSIS_PROCESSING,
    ANALYSIS_SUCCESS,
    CFG_LLM,
    CFG_LOG_PLATFORM,
    CFG_NOTIFY_CHANNEL,
    CFG_ZABBIX,
)
from app.models.kb import (
    KB_SOURCE_AI_REPORT,
    KB_SOURCE_MANUAL,
    KB_SOURCE_PATTERN,
    KB_SOURCE_REVIEW,
    KB_SOURCE_RUNBOOK,
    KB_STATUSES,
    KB_STATUS_APPROVED,
    KB_STATUS_ARCHIVED,
    KB_STATUS_DRAFT,
    KbItem,
    KbVersion,
)
from app.models.report import NotificationRecord, Report
from app.models.rbac import Role
from app.models.remediation import RemediationAction
from app.models.ipam import IPAddress, IPChangeLog, Subnet, Vlan
from app.models.asset import CIAttribute, CIChangeLog, CIInstance, CIRelation, CIType

__all__ = [
    "Agent",
    "Alert",
    "AlertStateLog",
    "RevokedToken",
    "IntegrationConfig",
    "SystemSetting",
    "Report",
    "NotificationRecord",
    "RemediationAction",
    "Role",
    "Vlan",
    "Subnet",
    "IPAddress",
    "IPChangeLog",
    "CIType",
    "CIAttribute",
    "CIInstance",
    "CIRelation",
    "CIChangeLog",
    "KbItem",
    "KbVersion",
    "KB_SOURCE_AI_REPORT",
    "KB_SOURCE_REVIEW",
    "KB_SOURCE_RUNBOOK",
    "KB_SOURCE_PATTERN",
    "KB_SOURCE_MANUAL",
    "KB_STATUS_DRAFT",
    "KB_STATUS_APPROVED",
    "KB_STATUS_ARCHIVED",
    "ALERT_PROBLEM",
    "ALERT_RESOLVED",
    "ANALYSIS_PENDING",
    "ANALYSIS_PROCESSING",
    "ANALYSIS_SUCCESS",
    "ANALYSIS_FAILED",
    "CFG_ZABBIX",
    "CFG_LLM",
    "CFG_LOG_PLATFORM",
    "CFG_NOTIFY_CHANNEL",
]
