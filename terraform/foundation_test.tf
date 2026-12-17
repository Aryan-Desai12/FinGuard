resource "aws_sns_topic" "foundation_test" {
  name = "finguard-${var.environment}-foundation-test"
}

output "foundation_test_topic_arn" {
  description = "ARN of the foundation test SNS topic"
  value       = aws_sns_topic.foundation_test.arn
}
