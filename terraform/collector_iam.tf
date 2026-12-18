locals {
  collector_function_name    = "finguard-${var.environment}-cost-collector"
  collector_metric_namespace = "FinGuard/CostCollector"
}

resource "aws_cloudwatch_log_group" "collector" {
  name              = "/aws/lambda/${local.collector_function_name}"
  retention_in_days = 14
}

resource "aws_iam_role" "collector" {
  name = "finguard-${var.environment}-collector-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "collector" {
  name = "FinGuardCollectorPolicy"
  role = aws_iam_role.collector.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadCostExplorer"
        Effect = "Allow"
        Action = [
          "ce:GetCostAndUsage",
          "ce:GetCostForecast"
        ]
        Resource = "*"
      },
      {
        Sid    = "ManageCostRecords"
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query",
          "dynamodb:ConditionCheckItem"
        ]
        Resource = aws_dynamodb_table.cost_history.arn
      },
      {
        Sid    = "WriteCollectorLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.collector.arn}:*"
      },
      {
        Sid      = "PublishCollectorMetrics"
        Effect   = "Allow"
        Action   = "cloudwatch:PutMetricData"
        Resource = "*"

        Condition = {
          StringEquals = {
            "cloudwatch:namespace" = local.collector_metric_namespace
          }
        }
      }
    ]
  })
}

output "collector_role_arn" {
  description = "Collector Lambda execution role ARN"
  value       = aws_iam_role.collector.arn
}
