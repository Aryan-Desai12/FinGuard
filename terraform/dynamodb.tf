resource "aws_dynamodb_table" "cost_history" {
  name         = "finguard-${var.environment}-cost-history"
  billing_mode = "PAY_PER_REQUEST"

  hash_key  = "PK"
  range_key = "SK"

  deletion_protection_enabled = true

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  attribute {
    name = "team"
    type = "S"
  }

  attribute {
    name = "owner"
    type = "S"
  }

  attribute {
    name = "date"
    type = "S"
  }

  global_secondary_index {
    name            = "by-team"
    projection_type = "ALL"

    key_schema {
      attribute_name = "team"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "date"
      key_type       = "RANGE"
    }
  }

  global_secondary_index {
    name            = "by-owner"
    projection_type = "ALL"

    key_schema {
      attribute_name = "owner"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "date"
      key_type       = "RANGE"
    }
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

output "cost_table_name" {
  description = "DynamoDB cost history table name"
  value       = aws_dynamodb_table.cost_history.name
}

output "cost_table_arn" {
  description = "DynamoDB cost history table ARN"
  value       = aws_dynamodb_table.cost_history.arn
}
