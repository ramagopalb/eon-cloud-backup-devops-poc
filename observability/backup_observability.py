"""
Eon Cloud Backup Platform - Observability Stack
Prometheus alerting rules and Grafana dashboards for backup health monitoring.
"""
import yaml
import json
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from enum import Enum

logger = logging.getLogger(__name__)


class AlertSeverity(Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


@dataclass
class BackupAlert:
    name: str
    expr: str
    severity: AlertSeverity
    duration: str
    summary: str
    description: str
    labels: Dict[str, str] = field(default_factory=dict)


@dataclass
class BackupSLO:
    service: str
    target_rpo_hours: float   # Recovery Point Objective
    target_rto_hours: float   # Recovery Time Objective
    success_rate_target: float  # e.g. 0.999


class BackupPrometheusRuleManager:
    """Manages Prometheus alerting rules for Eon backup platform."""

    DEFAULT_BACKUP_RULES = [
        BackupAlert(
            name="BackupJobFailed",
            expr='backup_job_status{status="failed"} > 0',
            severity=AlertSeverity.CRITICAL,
            duration="0m",
            summary="Backup job has failed",
            description="Backup job {{ $labels.job_name }} has failed. Immediate investigation required.",
            labels={"team": "devops", "platform": "eon-backup"},
        ),
        BackupAlert(
            name="BackupJobDurationHigh",
            expr="backup_duration_seconds > 3600",
            severity=AlertSeverity.WARNING,
            duration="15m",
            summary="Backup job taking too long",
            description="Backup job {{ $labels.job_name }} has been running for over 1 hour",
            labels={"team": "devops"},
        ),
        BackupAlert(
            name="BackupStorageCapacityHigh",
            expr="backup_storage_usage_bytes / backup_storage_capacity_bytes > 0.85",
            severity=AlertSeverity.WARNING,
            duration="10m",
            summary="Backup storage usage > 85%",
            description="Storage bucket {{ $labels.bucket }} is {{ $value | humanizePercentage }} full",
            labels={"team": "devops"},
        ),
        BackupAlert(
            name="BackupSuccessRateLow",
            expr='rate(backup_jobs_total{status="success"}[1h]) / rate(backup_jobs_total[1h]) < 0.95',
            severity=AlertSeverity.CRITICAL,
            duration="5m",
            summary="Backup success rate below 95%",
            description="Backup success rate has dropped below 95% over the last hour",
            labels={"team": "devops", "slo": "backup-reliability"},
        ),
        BackupAlert(
            name="RecoveryTestFailed",
            expr='backup_recovery_test_status{result="failed"} > 0',
            severity=AlertSeverity.CRITICAL,
            duration="0m",
            summary="Recovery test failed",
            description="Recovery test for backup {{ $labels.backup_id }} has failed — data may not be recoverable",
            labels={"team": "devops", "priority": "p1"},
        ),
        BackupAlert(
            name="BackupChecksumMismatch",
            expr='backup_checksum_validation_failures_total > 0',
            severity=AlertSeverity.CRITICAL,
            duration="0m",
            summary="Backup checksum validation failure",
            description="Backup integrity check failed — possible data corruption detected",
            labels={"team": "devops", "priority": "p1"},
        ),
        BackupAlert(
            name="MultiCloudReplicationLag",
            expr="backup_replication_lag_seconds > 3600",
            severity=AlertSeverity.WARNING,
            duration="30m",
            summary="Multi-cloud replication lag > 1 hour",
            description="Cross-cloud backup replication is lagging — RPO may be breached",
            labels={"team": "devops"},
        ),
        BackupAlert(
            name="BackupScheduleMissed",
            expr='time() - backup_last_successful_timestamp_seconds > backup_expected_interval_seconds * 1.5',
            severity=AlertSeverity.WARNING,
            duration="10m",
            summary="Scheduled backup missed",
            description="Backup {{ $labels.schedule_name }} has missed its scheduled window",
            labels={"team": "devops"},
        ),
    ]

    def __init__(self):
        self.rules = self.DEFAULT_BACKUP_RULES.copy()
        self.rule_group_name = "eon-backup-platform"

    def add_rule(self, rule: BackupAlert) -> None:
        """Add a custom alerting rule."""
        self.rules.append(rule)

    def get_rules_by_severity(self, severity: AlertSeverity) -> List[BackupAlert]:
        """Get all rules at a given severity level."""
        return [r for r in self.rules if r.severity == severity]

    def export_to_yaml(self) -> str:
        """Export rules as Prometheus YAML format."""
        rules_yaml = {
            "groups": [{
                "name": self.rule_group_name,
                "rules": [
                    {
                        "alert": rule.name,
                        "expr": rule.expr,
                        "for": rule.duration,
                        "labels": {
                            "severity": rule.severity.value,
                            **rule.labels,
                        },
                        "annotations": {
                            "summary": rule.summary,
                            "description": rule.description,
                        },
                    }
                    for rule in self.rules
                ],
            }],
        }
        return yaml.dump(rules_yaml, default_flow_style=False)

    def validate_rules(self) -> List[str]:
        """Validate all alerting rules for completeness."""
        errors = []
        for rule in self.rules:
            if not rule.name:
                errors.append("Rule missing name")
            if not rule.expr:
                errors.append(f"Rule {rule.name} missing expression")
        return errors

    def get_rule_count(self) -> int:
        return len(self.rules)


class BackupGrafanaDashboardManager:
    """Manages Grafana dashboards for Eon backup platform."""

    def __init__(self):
        self.dashboards: List[Dict[str, Any]] = []
        self._create_default_dashboards()

    def _create_default_dashboards(self):
        """Create default Eon backup platform dashboards."""
        self.dashboards.extend([
            {
                "title": "Eon Backup Health Overview",
                "uid": "eon-backup-health",
                "tags": ["eon", "backup", "health"],
                "panels": [
                    {"title": "Backup Success Rate", "type": "stat", "expr": 'rate(backup_jobs_total{status="success"}[1h]) / rate(backup_jobs_total[1h])'},
                    {"title": "Active Backup Jobs", "type": "gauge", "expr": 'count(backup_job_status{status="running"})'},
                    {"title": "Backup Duration Histogram", "type": "heatmap", "expr": "backup_duration_seconds"},
                    {"title": "Last Backup Timestamp", "type": "table", "expr": "backup_last_successful_timestamp_seconds"},
                ],
            },
            {
                "title": "Eon Multi-Cloud Storage",
                "uid": "eon-storage-overview",
                "tags": ["eon", "storage", "cost"],
                "panels": [
                    {"title": "Storage Usage by Provider", "type": "bar", "expr": "backup_storage_usage_bytes"},
                    {"title": "Storage Cost Estimate", "type": "stat", "expr": "backup_storage_cost_usd"},
                    {"title": "Object Count by Bucket", "type": "table", "expr": "backup_objects_total"},
                    {"title": "Cross-Cloud Replication Lag", "type": "graph", "expr": "backup_replication_lag_seconds"},
                ],
            },
            {
                "title": "Eon Recovery & SLO",
                "uid": "eon-recovery-slo",
                "tags": ["eon", "recovery", "slo"],
                "panels": [
                    {"title": "Recovery Test Success Rate", "type": "stat"},
                    {"title": "RPO Compliance", "type": "gauge"},
                    {"title": "RTO Performance", "type": "graph"},
                    {"title": "SLO Error Budget Burn Rate", "type": "graph"},
                ],
            },
        ])

    def get_dashboard_by_uid(self, uid: str) -> Optional[Dict]:
        """Get dashboard by UID."""
        return next((d for d in self.dashboards if d["uid"] == uid), None)

    def export_to_json(self, dashboard: Dict) -> str:
        """Export dashboard as Grafana JSON format."""
        return json.dumps(dashboard, indent=2)

    def get_dashboard_count(self) -> int:
        return len(self.dashboards)

    def list_dashboard_titles(self) -> List[str]:
        return [d["title"] for d in self.dashboards]


class BackupSLOManager:
    """Manages Service Level Objectives for Eon backup platform."""

    DEFAULT_SLOS = [
        BackupSLO(service="backup-jobs", target_rpo_hours=1.0, target_rto_hours=4.0, success_rate_target=0.999),
        BackupSLO(service="recovery-operations", target_rpo_hours=0.5, target_rto_hours=2.0, success_rate_target=0.9999),
        BackupSLO(service="cross-cloud-replication", target_rpo_hours=2.0, target_rto_hours=8.0, success_rate_target=0.99),
    ]

    def __init__(self):
        self.slos = self.DEFAULT_SLOS.copy()

    def add_slo(self, slo: BackupSLO) -> None:
        self.slos.append(slo)

    def get_slo_by_service(self, service: str) -> Optional[BackupSLO]:
        return next((s for s in self.slos if s.service == service), None)

    def calculate_error_budget(self, slo: BackupSLO) -> Dict[str, Any]:
        """Calculate error budget for a backup SLO."""
        window_minutes = 30 * 24 * 60  # 30-day window
        allowed_failures_pct = (1 - slo.success_rate_target) * 100
        allowed_downtime_minutes = window_minutes * (1 - slo.success_rate_target)
        return {
            "service": slo.service,
            "target_success_rate_pct": slo.success_rate_target * 100,
            "rpo_hours": slo.target_rpo_hours,
            "rto_hours": slo.target_rto_hours,
            "allowed_failures_pct": round(allowed_failures_pct, 4),
            "allowed_downtime_minutes": round(allowed_downtime_minutes, 2),
        }

    def validate_slos(self) -> List[str]:
        """Validate SLO configurations."""
        errors = []
        for slo in self.slos:
            if slo.success_rate_target <= 0 or slo.success_rate_target > 1:
                errors.append(f"Invalid success rate for {slo.service}: {slo.success_rate_target}")
            if slo.target_rpo_hours <= 0:
                errors.append(f"Invalid RPO for {slo.service}: {slo.target_rpo_hours}")
        return errors
