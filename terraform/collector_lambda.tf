data "archive_file" "collector" {
  type        = "zip"
  output_path = "${path.module}/.terraform/cost-collector.zip"

  source {
    content  = file("${path.module}/../lambda/collector/handler.py")
    filename = "handler.py"
  }

  source {
    content  = file("${path.module}/../lambda/collector/cost_explorer.py")
    filename = "cost_explorer.py"
  }

  source {
    content  = file("${path.module}/../lambda/collector/forecast.py")
    filename = "forecast.py"
  }

  source {
    content  = file("${path.module}/../lambda/collector/idempotency.py")
    filename = "idempotency.py"
  }

  source {
    content  = file("${path.module}/../lambda/collector/persistence.py")
    filename = "persistence.py"
  }

  source {
    content  = file("${path.module}/../lambda/collector/refresh.py")
    filename = "refresh.py"
  }
}


resource "aws_lambda_function" "collector" {
  function_name = local.collector_function_name
  description   = "FinGuard daily AWS cost collector"

  role    = aws_iam_role.collector.arn
  handler = "handler.lambda_handler"
  runtime = "python3.12"

  filename         = data.archive_file.collector.output_path
  source_code_hash = data.archive_file.collector.output_base64sha256

  memory_size   = 256
  timeout       = 180
  architectures = ["x86_64"]

  environment {
    variables = {
      COST_TABLE_NAME = aws_dynamodb_table.cost_history.name
    }
  }

  depends_on = [
    aws_iam_role_policy.collector,
    aws_cloudwatch_log_group.collector
  ]
}


output "collector_lambda_name" {
  value = aws_lambda_function.collector.function_name
}

output "collector_lambda_arn" {
  value = aws_lambda_function.collector.arn
}
