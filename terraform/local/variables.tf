variable "wait_for_models" {
  type        = bool
  default     = false
  description = <<-EOT
    When true, `terraform apply` also waits for the ollama pod to become Ready
    (i.e. BOTH models finished pulling) before returning. This can add several
    minutes on a cold cluster. When false (default), apply waits only for the
    API, since the app works via fast model / extractive fallback while Mistral
    is still downloading.
  EOT
}
