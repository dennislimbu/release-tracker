variable "repo_url" {
  description = "HTTPS address of the GitHub repository that Argo CD watches."
  type        = string

  validation {
    condition     = startswith(var.repo_url, "https://")
    error_message = "Use the HTTPS address, such as https://github.com/owner/release-tracker."
  }
}

variable "cluster_name" {
  description = "Name of the local Kubernetes cluster."
  type        = string
  default     = "release-tracker"
}

variable "node_image" {
  description = "Kubernetes version to run, pinned so that every rebuild is the same."
  type        = string
  default     = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"
}

variable "app_port" {
  description = "Port on this computer for the release tracker."
  type        = number
  default     = 8080
}

variable "argocd_port" {
  description = "Port on this computer for Argo CD."
  type        = number
  default     = 8081
}
