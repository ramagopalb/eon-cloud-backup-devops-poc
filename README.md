# Eon Cloud Backup DevOps POC

A proof-of-concept demonstrating DevOps infrastructure for a cloud-native backup and recovery platform — aligned to Eon's (eonio.com) DevOps Engineer requirements.

## What This Demonstrates

- **Multi-cloud backup orchestration** — automated data protection pipelines across AWS S3, Azure Blob, and GCP GCS
- **Kubernetes-native recovery automation** — backup jobs, recovery workflows, and health monitoring using K8s CRDs
- **Terraform IaC** for multi-cloud backup infrastructure provisioning
- **CI/CD pipeline** with security scanning, backup validation, and recovery testing
- **Observability** — Prometheus rules and Grafana dashboards for backup health and SLO tracking

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    Eon Cloud Backup Platform                     │
├──────────────────┬───────────────────┬──────────────────────────┤
│  Backup          │  Multi-Cloud      │  Observability           │
│  Orchestrator    │  Storage (S3/     │  Prometheus/Grafana      │
│  (K8s Jobs)      │  Azure/GCP)       │  Backup SLO tracking     │
├──────────────────┴───────────────────┴──────────────────────────┤
│              Terraform IaC (AWS + Azure + GCP)                   │
└─────────────────────────────────────────────────────────────────┘
```

## Modules

| Module | Description |
|--------|-------------|
| `backup_orchestrator/` | K8s-native backup job orchestration and recovery automation |
| `multi_cloud_storage/` | Multi-cloud storage manager (AWS S3, Azure Blob, GCP GCS) |
| `cicd_pipeline/` | CI/CD pipeline with backup validation and security scanning |
| `observability/` | Prometheus alerting rules + Grafana backup dashboards |
| `tests/` | 20+ automated tests for all platform components |

## Skills Alignment — Eon DevOps Engineer

- Multi-cloud infrastructure (AWS + Azure + GCP) — EKS/AKS/GKE
- Terraform IaC (AWS + Azure + GCP)
- CI/CD pipeline engineering with security gates
- Kubernetes operations and managed services
- DevSecOps mindset for cloud backup security
- Data-intensive infrastructure automation

## Running Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```
