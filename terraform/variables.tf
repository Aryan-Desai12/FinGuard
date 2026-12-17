variable "aws_region" {
  description = "AWS deployment region"
  type        = string
  default     = "ap-southeast-2"
}

variable "aws_account_id" {
  description = "Permitted AWS account ID"
  type        = string
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "team" {
  description = "Team responsible for infrastructure"
  type        = string
  default     = "platform"
}

variable "cost_center" {
  description = "Financial cost center"
  type        = string
  default     = "platform-engineering"
}

variable "owner" {
  description = "Infrastructure owner"
  type        = string
  default     = "Aryan-Desai12"
}
