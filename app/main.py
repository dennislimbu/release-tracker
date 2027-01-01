"""Web pages and API for the release tracker."""

import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import Deployment, Release, get_session, now, prepare_database
from app.metrics import delivery_metrics

VERSION = os.getenv("APP_VERSION", "dev")
FOLDER = Path(__file__).parent

ReleaseType = Literal["bug fix", "improvement", "documentation"]
ReleaseStatus = Literal["planned", "in progress", "in review", "released"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    prepare_database()
    yield


app = FastAPI(title="Release tracker", version=VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FOLDER / "static"), name="static")
templates = Jinja2Templates(directory=FOLDER / "templates")
Database = Annotated[Session, Depends(get_session)]


class NewRelease(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    type: ReleaseType


class ReleaseChange(BaseModel):
    status: ReleaseStatus | None = None
    design_approved: bool | None = None
    frontend_approved: bool | None = None


class ReleaseOut(NewRelease):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: ReleaseStatus
    design_approved: bool
    frontend_approved: bool
    created_at: datetime


class NewDeployment(BaseModel):
    version: str = Field(min_length=1, max_length=50)
    environment: str = Field(min_length=1, max_length=30)
    status: Literal["succeeded", "failed"]
    committed_at: AwareDatetime


class DeploymentOut(NewDeployment):
    model_config = ConfigDict(from_attributes=True)
    id: int
    deployed_at: datetime


def require_api_key(x_api_key: Annotated[str, Header()] = "") -> None:
    """Only the pipeline holds this key, so nobody else can change the figures."""
    expected = os.getenv("API_KEY", "")
    if not expected or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "A valid X-API-Key header is required")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    # The interactive API page at /docs loads its scripts from a public CDN.
    if request.url.path != "/docs":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
    return response


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(request: Request, db: Database):
    deployments = list_deployments(db)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "version": VERSION,
            "releases": list_releases(db),
            "deployments": deployments[:10],
            "metrics": delivery_metrics(deployments, now()),
            "types": ReleaseType.__args__,
            "statuses": ReleaseStatus.__args__,
        },
    )


@app.get("/healthz")
def healthy():
    """The process is running."""
    return {"status": "ok", "version": VERSION}


@app.get("/readyz")
def ready(db: Database):
    """The app can reach its database, so it can take traffic."""
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/api/releases", response_model=list[ReleaseOut])
def list_releases(db: Database):
    return db.scalars(select(Release).order_by(Release.id.desc()).limit(200)).all()


@app.post("/api/releases", response_model=ReleaseOut, status_code=201)
def create_release(new: NewRelease, db: Database):
    release = Release(**new.model_dump())
    db.add(release)
    db.commit()
    return release


@app.patch("/api/releases/{release_id}", response_model=ReleaseOut)
def update_release(release_id: int, change: ReleaseChange, db: Database):
    release = db.get(Release, release_id)
    if release is None:
        raise HTTPException(404, "Release not found")
    for field, value in change.model_dump(exclude_none=True).items():
        setattr(release, field, value)
    if release.status == "released" and not (release.design_approved and release.frontend_approved):
        db.rollback()
        raise HTTPException(409, "Design and front end must both approve before release")
    db.commit()
    return release


@app.get("/api/deployments", response_model=list[DeploymentOut])
def list_deployments(db: Database):
    newest_first = (Deployment.deployed_at.desc(), Deployment.id.desc())
    return db.scalars(select(Deployment).order_by(*newest_first).limit(500)).all()


@app.post(
    "/api/deployments",
    response_model=DeploymentOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def record_deployment(new: NewDeployment, db: Database, response: Response):
    latest = db.scalars(
        select(Deployment)
        .where(Deployment.environment == new.environment)
        .order_by(Deployment.id.desc())
        .limit(1)
    ).first()
    # Argo CD may report the same sync twice. Counting it once keeps figures right.
    if latest and (latest.version, latest.status) == (new.version, new.status):
        response.status_code = 200
        return latest
    deployment = Deployment(**new.model_dump())
    db.add(deployment)
    db.commit()
    return deployment


@app.get("/api/metrics")
def metrics(db: Database):
    return delivery_metrics(list_deployments(db), now())
