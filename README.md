# FinGuard

An automated cloud cost governance and control platform designed to prevent unexpected cloud expenses and improve infrastructure cost visibility.

## Overview

FinGuard combines preventive and reactive cost governance through a dual-loop architecture:

- **Inner Loop — Preventive Governance:** Evaluates infrastructure changes before deployment, enforces cost policies and identifies potential budget violations.
- **Outer Loop — Continuous Monitoring:** Monitors AWS spending, tracks historical cost trends and generates alerts for budget breaches.

## Planned Features

- Automated infrastructure cost estimation
- Pull request-based cost policy enforcement
- Budget guardrails and exception management
- Continuous AWS cost monitoring
- Historical cost analysis and visualization
- Automated notifications and alerts

## Tech Stack

- **Cloud:** AWS
- **Infrastructure as Code:** Terraform
- **CI/CD:** GitHub Actions
- **Compute:** AWS Lambda
- **Database:** DynamoDB
- **Monitoring:** AWS Cost Explorer, EventBridge
- **Notifications:** Amazon SNS, Slack
- **Frontend:** React
- **Deployment:** Amazon S3, CloudFront

## Project Status

Under active development.