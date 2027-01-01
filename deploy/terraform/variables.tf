variable "project_id" {
  description = "GCP project to deploy into."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run and Artifact Registry."
  type        = string
  default     = "us-central1"
}

variable "image" {
  description = "Container image, e.g. us-central1-docker.pkg.dev/PROJECT/meeting-action-agent/agent:TAG"
  type        = string
}

variable "agent_model" {
  description = "Model for extractor, reviewer and follow-up agents."
  type        = string
  default     = "gemini-3.8-flash"
}

variable "router_model" {
  description = "Cheaper model for the coordinator (routing)."
  type        = string
  default     = "gemini-3.5-flash-lite"
}

variable "max_instances" {
  description = "Upper bound on Cloud Run instances (cost guardrail)."
  type        = number
  default     = 3
}

variable "invoker_members" {
  description = "Principals allowed to call the service, e.g. [\"user:alice@example.com\"]."
  type        = list(string)
  default     = []
}
