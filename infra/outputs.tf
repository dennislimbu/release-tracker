output "app_url" {
  value = "http://localhost:${var.app_port}"
}

output "argocd_url" {
  value = "http://localhost:${var.argocd_port}"
}

output "argocd_password" {
  description = "Sign in to Argo CD as admin with this password."
  value       = data.kubernetes_secret_v1.argocd_admin.data["password"]
  sensitive   = true
}

output "team_lead_password" {
  description = "First sign-in to the app, as teamlead. Change it on the Account page."
  value       = random_password.team_lead.result
  sensitive   = true
}
