# Release tracker

A small web app for teams that ship bug fixes, improvements and documentation.
Design and front end must both approve a release before it can go out.

People sign in as a developer or a team lead. Every change to a release is kept
in a history: who made it, when, on which release, and the old and new values.
Developers see their own changes and team leads see everyone's.

The app also records each of its own deployments and works out the four DORA
measures: deployment frequency, lead time, change failure rate and time to recover.

## How a change reaches users

```mermaid
flowchart LR
  dev[Developer pushes to GitHub] --> checks[Code, security and<br>infrastructure checks]
  checks --> verify[Build image, deploy to a<br>temporary cluster, test it]
  verify --> registry[Publish the tested image]
  registry --> git[Write the new version<br>into Git]
  git --> argo[Argo CD notices and<br>updates the cluster]
  argo --> app[Two copies of the app<br>and PostgreSQL]
  argo --> report[Report the result<br>to the tracker]
  tf[Terraform] -. creates cluster, secrets and Argo CD .-> argo
```

| Part | Tool | Where |
|---|---|---|
| App | Python, FastAPI, PostgreSQL | `app/` |
| Container | Docker | `Dockerfile` |
| Orchestration | Kubernetes (kind), Kustomize | `k8s/` |
| Infrastructure as code | Terraform | `infra/` |
| CI/CD | GitHub Actions | `.github/workflows/pipeline.yml` |
| GitOps | Argo CD | set up in `infra/main.tf` |
| API and unit tests | pytest | `tests/` |
| Static code checks | Ruff, Bandit, CodeQL | pipeline |
| Security | Gitleaks, Trivy, OWASP ZAP | pipeline |
| Load test | k6 | `tests/performance/load.js` |

## Run it on Windows

You need Docker Desktop (running), Git, Terraform and kubectl. In PowerShell:

```powershell
git clone <address of this repository>
cd release-tracker\infra
$env:TF_VAR_repo_url = (git remote get-url origin) -replace '\.git$'
terraform init
terraform apply
```

Type `yes` when asked. The first run downloads a few gigabytes. Then open:

- the app at <http://localhost:8080>, signing in as `teamlead` with the password from
  `terraform output -raw team_lead_password`. Change it on the Account page, then
  add the rest of the team there.
- Argo CD at <http://localhost:8081>, signing in as `admin` with the password from
  `terraform output -raw argocd_password`

To use `kubectl`, run `$env:KUBECONFIG = "$PWD\release-tracker-config"` in the
`infra` folder first.

| Problem | Fix |
|---|---|
| `terraform apply` cannot connect to Docker | Start Docker Desktop and wait until it says it is running |
| Port 8080 or 8081 is in use | `terraform apply -var app_port=9080 -var argocd_port=9081` |
| Nothing loads after a restart | `docker start release-tracker-control-plane`, then wait two minutes |
| Start again from nothing | `terraform destroy`, then `terraform apply` |

Argo CD reads this repository and its container image without signing in, so
both must be public.

## Work on the app without the cluster

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
$env:TEAM_LEAD_PASSWORD = "choose-a-password"
uvicorn app.main:app --reload
```

The app is then at <http://localhost:8000>, where you sign in as `teamlead`. It
uses a local SQLite file, and the interactive API page is at
<http://localhost:8000/docs>.

The pipeline commits the new version number after each release, so run `git pull`
before you start the next change.

## Known limits

- It runs on one computer with one database copy, so it is not highly available.
- An account cannot be removed, and a forgotten password cannot be reset, without
  editing the database. Wrong passwords are not limited. A real team would use its
  company sign-in instead.
- The history covers releases. It does not record new accounts or password changes.
- Terraform keeps the generated passwords in its local state file. A shared setup
  would need encrypted remote state and a secrets manager.
- Change failure rate counts deployments that failed to start. It does not see
  faults that users find later.
