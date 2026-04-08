"""
Tests for Eon Cloud Backup DevOps Platform POC
Covers: Backup Orchestration, Multi-Cloud Storage, CI/CD Pipeline, Observability
"""
import pytest
import yaml
import hashlib
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from backup_orchestrator.backup_orchestrator import (
    BackupOrchestrator, BackupScheduler, BackupTarget, BackupJob,
    BackupType, StorageProvider, RetentionPolicy, BackupStatus
)
from multi_cloud_storage.storage_manager import (
    MultiCloudStorageManager, StorageConfig, StorageClass, EncryptionType, StorageObject
)
from cicd_pipeline.backup_pipeline import (
    BackupDeploymentPipeline, BackupValidator, PipelineStage
)
from observability.backup_observability import (
    BackupPrometheusRuleManager, BackupGrafanaDashboardManager, BackupSLOManager,
    BackupSLO, AlertSeverity, BackupAlert
)


# ===== BACKUP ORCHESTRATOR TESTS =====

class TestBackupOrchestrator:
    @pytest.fixture
    def orchestrator(self):
        return BackupOrchestrator(dry_run=True)

    @pytest.fixture
    def target(self):
        return BackupTarget(
            name="postgres-db",
            source_type="database",
            source_path="/var/lib/postgresql",
            retention_policy=RetentionPolicy.DAILY_7,
        )

    def test_create_backup_job(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.FULL,
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        assert job is not None
        assert job.job_id != ""
        assert job.status == BackupStatus.PENDING

    def test_execute_backup(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.FULL,
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        result = orchestrator.execute_backup(job)
        assert result is True
        assert job.status == BackupStatus.COMPLETED
        assert job.size_bytes > 0

    def test_backup_checksum_generated(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.FULL,
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        orchestrator.execute_backup(job)
        assert len(job.checksum) == 64  # SHA256 hex length

    def test_verify_backup_success(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.INCREMENTAL,
            provider=StorageProvider.AZURE_BLOB,
            bucket="eon-backup-azure",
        )
        orchestrator.execute_backup(job)
        verified = orchestrator.verify_backup(job)
        assert verified is True

    def test_create_recovery_job(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.FULL,
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        orchestrator.execute_backup(job)
        recovery = orchestrator.create_recovery_job(
            backup_id=job.job_id,
            target_location="/restore/postgres-db",
            provider=StorageProvider.AWS_S3,
        )
        assert recovery.recovery_id != ""
        assert recovery.source_backup_id == job.job_id

    def test_execute_recovery(self, orchestrator, target):
        job = orchestrator.create_backup_job(
            target=target,
            backup_type=BackupType.FULL,
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        orchestrator.execute_backup(job)
        recovery = orchestrator.create_recovery_job(
            backup_id=job.job_id,
            target_location="/restore/postgres-db",
            provider=StorageProvider.AWS_S3,
        )
        result = orchestrator.execute_recovery(recovery)
        assert result is True
        assert recovery.status == BackupStatus.COMPLETED

    def test_backup_statistics(self, orchestrator, target):
        for i in range(3):
            job = orchestrator.create_backup_job(
                target=target,
                backup_type=BackupType.INCREMENTAL,
                provider=StorageProvider.AWS_S3,
                bucket="eon-backup-prod",
            )
            orchestrator.execute_backup(job)

        stats = orchestrator.get_backup_statistics()
        assert stats["total_jobs"] == 3
        assert stats["completed"] == 3
        assert stats["success_rate"] == 100.0

    def test_retention_schedule(self, orchestrator):
        schedule = orchestrator.get_retention_schedule(RetentionPolicy.DAILY_7)
        assert schedule["copies"] == 7
        assert schedule["interval_hours"] == 24

    def test_retention_schedule_weekly(self, orchestrator):
        schedule = orchestrator.get_retention_schedule(RetentionPolicy.WEEKLY_4)
        assert schedule["copies"] == 4

    def test_all_storage_providers(self, orchestrator, target):
        providers = [StorageProvider.AWS_S3, StorageProvider.AZURE_BLOB, StorageProvider.GCP_GCS]
        for provider in providers:
            job = orchestrator.create_backup_job(
                target=target,
                backup_type=BackupType.SNAPSHOT,
                provider=provider,
                bucket=f"eon-backup-{provider.value}",
            )
            result = orchestrator.execute_backup(job)
            assert result is True, f"Backup to {provider.value} should succeed"


class TestBackupScheduler:
    @pytest.fixture
    def scheduler(self):
        return BackupScheduler()

    @pytest.fixture
    def target(self):
        return BackupTarget(name="test-db", source_type="database", source_path="/db")

    def test_add_schedule(self, scheduler, target):
        schedule_id = scheduler.add_schedule(
            name="nightly-backup",
            target=target,
            cron_expr="0 2 * * *",
            provider=StorageProvider.AWS_S3,
            bucket="eon-backup-prod",
        )
        assert schedule_id != ""

    def test_get_schedule(self, scheduler, target):
        schedule_id = scheduler.add_schedule(
            name="weekly-backup",
            target=target,
            cron_expr="0 2 * * 0",
            provider=StorageProvider.AZURE_BLOB,
            bucket="eon-backup-azure",
        )
        schedule = scheduler.get_schedule(schedule_id)
        assert schedule is not None
        assert schedule["name"] == "weekly-backup"

    def test_disable_schedule(self, scheduler, target):
        schedule_id = scheduler.add_schedule(
            name="test-schedule",
            target=target,
            cron_expr="0 * * * *",
            provider=StorageProvider.GCP_GCS,
            bucket="eon-backup-gcp",
        )
        result = scheduler.disable_schedule(schedule_id)
        assert result is True
        schedule = scheduler.get_schedule(schedule_id)
        assert schedule["enabled"] is False

    def test_list_active_schedules(self, scheduler, target):
        scheduler.add_schedule("s1", target, "0 2 * * *", StorageProvider.AWS_S3, "bucket1")
        scheduler.add_schedule("s2", target, "0 3 * * *", StorageProvider.AWS_S3, "bucket2")
        active = scheduler.list_active_schedules()
        assert len(active) == 2

    def test_validate_valid_cron(self, scheduler):
        assert scheduler.validate_cron_expression("0 2 * * *") is True
        assert scheduler.validate_cron_expression("*/5 * * * *") is True
        assert scheduler.validate_cron_expression("0 0 1 * *") is True

    def test_validate_invalid_cron(self, scheduler):
        assert scheduler.validate_cron_expression("0 2 * *") is False  # only 4 parts
        assert scheduler.validate_cron_expression("") is False

    def test_predefined_schedules(self, scheduler):
        daily = scheduler.get_predefined_schedule("daily_2am")
        assert daily == "0 2 * * *"
        weekly = scheduler.get_predefined_schedule("weekly_sunday")
        assert weekly == "0 2 * * 0"


# ===== MULTI-CLOUD STORAGE TESTS =====

class TestMultiCloudStorageManager:
    @pytest.fixture
    def manager(self):
        return MultiCloudStorageManager(dry_run=True)

    @pytest.fixture
    def aws_config(self):
        return StorageConfig(
            provider="aws",
            region="eu-west-1",
            bucket_name="eon-backup-aws-prod",
            encryption=EncryptionType.KMS,
            versioning_enabled=True,
            tags={"environment": "prod", "managed_by": "terraform"},
        )

    def test_configure_storage(self, manager, aws_config):
        result = manager.configure_storage(aws_config)
        assert result is True

    def test_provider_endpoints(self, manager):
        assert "amazonaws.com" in manager.get_provider_endpoint("aws")
        assert "windows.net" in manager.get_provider_endpoint("azure")
        assert "googleapis.com" in manager.get_provider_endpoint("gcp")

    def test_upload_backup(self, manager, aws_config):
        manager.configure_storage(aws_config)
        obj = manager.upload_backup(
            bucket="eon-backup-aws-prod",
            key="backups/2026/04/07/postgres-full.tar.gz",
            data_size=1024 * 1024 * 512,
        )
        assert obj is not None
        assert obj.size_bytes == 1024 * 1024 * 512

    def test_list_backups(self, manager, aws_config):
        manager.configure_storage(aws_config)
        manager.upload_backup("eon-backup-aws-prod", "backups/day1.tar.gz", 1024)
        manager.upload_backup("eon-backup-aws-prod", "backups/day2.tar.gz", 2048)
        objs = manager.list_backups("eon-backup-aws-prod", prefix="backups/")
        assert len(objs) == 2

    def test_delete_backup(self, manager, aws_config):
        manager.configure_storage(aws_config)
        manager.upload_backup("eon-backup-aws-prod", "backups/old.tar.gz", 1024)
        result = manager.delete_backup("eon-backup-aws-prod", "backups/old.tar.gz")
        assert result is True
        objs = manager.list_backups("eon-backup-aws-prod")
        assert len(objs) == 0

    def test_cross_cloud_copy(self, manager):
        azure_config = StorageConfig(provider="azure", region="uksouth", bucket_name="eon-backup-azure")
        gcp_config = StorageConfig(provider="gcp", region="europe-west2", bucket_name="eon-backup-gcp")
        manager.configure_storage(azure_config)
        manager.configure_storage(gcp_config)
        manager.upload_backup("eon-backup-azure", "backup.tar.gz", 1024 * 1024)
        result = manager.copy_across_providers(
            "eon-backup-azure", "backup.tar.gz",
            "eon-backup-gcp", "replicas/backup.tar.gz",
        )
        assert result is True
        gcp_objs = manager.list_backups("eon-backup-gcp")
        assert len(gcp_objs) == 1

    def test_storage_class_transition(self, manager, aws_config):
        manager.configure_storage(aws_config)
        manager.upload_backup("eon-backup-aws-prod", "old-backup.tar.gz", 1024)
        result = manager.transition_storage_class(
            "eon-backup-aws-prod", "old-backup.tar.gz", StorageClass.COLD
        )
        assert result is True

    def test_cost_estimate(self, manager, aws_config):
        manager.configure_storage(aws_config)
        manager.upload_backup("eon-backup-aws-prod", "backup.tar.gz", 1024 * 1024 * 1024)  # 1GB
        costs = manager.get_cost_estimate("eon-backup-aws-prod")
        assert "total" in costs
        assert costs["total"] >= 0

    def test_operation_logging(self, manager, aws_config):
        manager.configure_storage(aws_config)
        manager.upload_backup("eon-backup-aws-prod", "backup1.tar.gz", 1024)
        manager.upload_backup("eon-backup-aws-prod", "backup2.tar.gz", 2048)
        assert manager.get_operation_count() == 2
        uploads = manager.get_operations_by_type("upload")
        assert len(uploads) == 2


# ===== CI/CD PIPELINE TESTS =====

class TestBackupDeploymentPipeline:
    @pytest.fixture
    def pipeline(self):
        return BackupDeploymentPipeline("eon-backup-service", "v2.1.0", dry_run=True)

    def test_build_stage(self, pipeline):
        result = pipeline.run_stage(PipelineStage.BUILD)
        assert result.success is True

    def test_sast_scan_stage(self, pipeline):
        result = pipeline.run_stage(PipelineStage.SAST_SCAN)
        assert result.success is True

    def test_backup_validation_stage(self, pipeline):
        result = pipeline.run_stage(PipelineStage.BACKUP_VALIDATION)
        assert result.success is True

    def test_recovery_test_stage(self, pipeline):
        pipeline.run_stage(PipelineStage.BACKUP_VALIDATION)
        result = pipeline.run_stage(PipelineStage.RECOVERY_TEST)
        assert result.success is True

    def test_full_pipeline(self, pipeline):
        success = pipeline.run_full_pipeline()
        assert success is True

    def test_pipeline_summary(self, pipeline):
        pipeline.run_full_pipeline()
        summary = pipeline.get_summary()
        assert summary["stages_run"] == 9
        assert summary["stages_passed"] == 9
        assert summary["stages_failed"] == 0


class TestBackupValidator:
    @pytest.fixture
    def validator(self):
        return BackupValidator()

    def test_valid_backup_checksum(self, validator):
        checksum = hashlib.sha256(b"backup_data").hexdigest()
        result = validator.validate_backup_integrity("backup-001", checksum, checksum, 1024)
        assert result.is_valid is True
        assert result.checksum_match is True

    def test_invalid_backup_checksum(self, validator):
        result = validator.validate_backup_integrity(
            "backup-002",
            "a" * 64,  # expected
            "b" * 64,  # actual (different)
            1024,
        )
        assert result.is_valid is False
        assert result.checksum_match is False

    def test_recovery_test(self, validator):
        checksum = hashlib.sha256(b"test").hexdigest()
        validator.validate_backup_integrity("backup-003", checksum, checksum, 1024)
        result = validator.test_recovery("backup-003")
        assert result is True

    def test_validation_summary(self, validator):
        checksum = hashlib.sha256(b"data").hexdigest()
        validator.validate_backup_integrity("b1", checksum, checksum, 1024)
        validator.validate_backup_integrity("b2", "a" * 64, "b" * 64, 1024)
        summary = validator.get_validation_summary()
        assert summary["total"] == 2
        assert summary["valid"] == 1
        assert summary["invalid"] == 1


# ===== OBSERVABILITY TESTS =====

class TestBackupPrometheusRuleManager:
    @pytest.fixture
    def manager(self):
        return BackupPrometheusRuleManager()

    def test_default_rules_loaded(self, manager):
        assert manager.get_rule_count() >= 7

    def test_critical_rules_exist(self, manager):
        critical = manager.get_rules_by_severity(AlertSeverity.CRITICAL)
        assert len(critical) >= 3

    def test_rules_have_required_fields(self, manager):
        for rule in manager.rules:
            assert rule.name, f"Rule missing name"
            assert rule.expr, f"Rule {rule.name} missing expression"
            assert rule.severity, f"Rule {rule.name} missing severity"

    def test_export_to_yaml(self, manager):
        yaml_str = manager.export_to_yaml()
        parsed = yaml.safe_load(yaml_str)
        assert "groups" in parsed
        rules = parsed["groups"][0]["rules"]
        assert len(rules) == manager.get_rule_count()

    def test_validate_rules(self, manager):
        errors = manager.validate_rules()
        assert errors == []

    def test_add_custom_rule(self, manager):
        initial = manager.get_rule_count()
        rule = BackupAlert(
            name="CustomBackupAlert",
            expr="custom_metric > 0",
            severity=AlertSeverity.WARNING,
            duration="5m",
            summary="Custom alert",
            description="Custom description",
        )
        manager.add_rule(rule)
        assert manager.get_rule_count() == initial + 1


class TestBackupGrafanaDashboardManager:
    @pytest.fixture
    def manager(self):
        return BackupGrafanaDashboardManager()

    def test_default_dashboards_created(self, manager):
        assert manager.get_dashboard_count() >= 3

    def test_backup_health_dashboard_exists(self, manager):
        dashboard = manager.get_dashboard_by_uid("eon-backup-health")
        assert dashboard is not None

    def test_storage_dashboard_exists(self, manager):
        dashboard = manager.get_dashboard_by_uid("eon-storage-overview")
        assert dashboard is not None

    def test_slo_dashboard_exists(self, manager):
        dashboard = manager.get_dashboard_by_uid("eon-recovery-slo")
        assert dashboard is not None

    def test_export_dashboard_json(self, manager):
        import json
        dashboard = manager.get_dashboard_by_uid("eon-backup-health")
        json_str = manager.export_to_json(dashboard)
        parsed = json.loads(json_str)
        assert "title" in parsed
        assert "panels" in parsed

    def test_dashboards_have_panels(self, manager):
        for dashboard in manager.dashboards:
            assert len(dashboard["panels"]) > 0


class TestBackupSLOManager:
    @pytest.fixture
    def manager(self):
        return BackupSLOManager()

    def test_default_slos_loaded(self, manager):
        assert len(manager.slos) >= 3

    def test_get_slo_by_service(self, manager):
        slo = manager.get_slo_by_service("backup-jobs")
        assert slo is not None
        assert slo.target_rpo_hours > 0

    def test_error_budget_calculation(self, manager):
        slo = BackupSLO(service="test", target_rpo_hours=1.0, target_rto_hours=4.0, success_rate_target=0.999)
        budget = manager.calculate_error_budget(slo)
        assert budget["target_success_rate_pct"] == 99.9
        assert abs(budget["allowed_downtime_minutes"] - 43.2) < 0.1

    def test_all_error_budgets_positive(self, manager):
        for slo in manager.slos:
            budget = manager.calculate_error_budget(slo)
            assert budget["allowed_downtime_minutes"] > 0

    def test_validate_slos(self, manager):
        errors = manager.validate_slos()
        assert errors == []

    def test_add_custom_slo(self, manager):
        initial = len(manager.slos)
        slo = BackupSLO(service="custom-service", target_rpo_hours=2.0, target_rto_hours=6.0, success_rate_target=0.995)
        manager.add_slo(slo)
        assert len(manager.slos) == initial + 1
