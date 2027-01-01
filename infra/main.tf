# 1. The Kubernetes cluster, running inside Docker on this computer.
resource "kind_cluster" "this" {
  name           = var.cluster_name
  node_image     = var.node_image
  wait_for_ready = true

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role = "control-plane"

      extra_port_mappings {
        container_port = 30080
        host_port      = var.app_port
        listen_address = "127.0.0.1"
      }
      extra_port_mappings {
        container_port = 30081
        host_port      = var.argocd_port
        listen_address = "127.0.0.1"
      }
    }
  }
}

# 2. The app's namespace and its secrets, generated here so none are in Git.
resource "kubernetes_namespace_v1" "app" {
  metadata {
    name = "release-tracker"
  }
}

resource "random_password" "database" {
  length  = 32
  special = false
}

resource "random_password" "api_key" {
  length  = 32
  special = false
}

resource "random_password" "session_key" {
  length  = 64
  special = false
}

resource "random_password" "team_lead" {
  length  = 20
  special = false
}

resource "kubernetes_secret_v1" "app" {
  metadata {
    name      = "release-tracker"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }

  data = {
    POSTGRES_PASSWORD  = random_password.database.result
    DATABASE_URL       = "postgresql+psycopg://tracker:${random_password.database.result}@database:5432/tracker"
    API_KEY            = random_password.api_key.result
    SESSION_KEY        = random_password.session_key.result
    TEAM_LEAD_PASSWORD = random_password.team_lead.result
  }
}

# 3. Argo CD, with the parts this project does not use switched off.
resource "helm_release" "argocd" {
  name             = "argocd"
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = "10.21.2"
  namespace        = "argocd"
  create_namespace = true
  timeout          = 900

  values = [yamlencode({
    dex            = { enabled = false }
    notifications  = { enabled = false }
    applicationSet = { replicas = 0 }
    configs = {
      # Argo CD is only reachable from this computer, so plain HTTP is enough.
      params = { "server.insecure" = true }
      cm = {
        "timeout.reconciliation"        = "30s"
        "timeout.reconciliation.jitter" = "0s"
      }
    }
    server = {
      service = { type = "NodePort", nodePortHttp = 30081 }
    }
  })]
}

# 4. The instruction to Argo CD: keep the cluster matching this Git folder.
resource "helm_release" "app" {
  name       = "release-tracker"
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argocd-apps"
  version    = "2.0.10"
  namespace  = helm_release.argocd.namespace

  values = [yamlencode({
    applications = {
      release-tracker = {
        namespace = helm_release.argocd.namespace
        project   = "default"
        source = {
          repoURL        = var.repo_url
          targetRevision = "main"
          path           = "k8s/overlays/production"
        }
        destination = {
          server    = "https://kubernetes.default.svc"
          namespace = kubernetes_namespace_v1.app.metadata[0].name
        }
        syncPolicy = {
          automated = { prune = true, selfHeal = true }
          # After a failure, try again with the newest commit, so that a fix is
          # picked up without waiting for the broken version to run out of tries.
          retry = {
            limit   = 5
            refresh = true
            backoff = { duration = "10s", factor = 2, maxDuration = "1m" }
          }
        }
      }
    }
  })]

  depends_on = [kubernetes_secret_v1.app]
}

data "kubernetes_secret_v1" "argocd_admin" {
  metadata {
    name      = "argocd-initial-admin-secret"
    namespace = helm_release.argocd.namespace
  }
}
