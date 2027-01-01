"""Web pages and API for the release tracker."""

import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.database import (
    Change,
    Deployment,
    Release,
    User,
    get_session,
    now,
    prepare_database,
)
from app.metrics import delivery_metrics
from app.passwords import NO_SUCH_USER, hash_password, password_matches

VERSION = os.getenv("APP_VERSION", "dev")
FOLDER = Path(__file__).parent

ReleaseType = Literal["bug fix", "improvement", "documentation"]
ReleaseStatus = Literal["planned", "in progress", "in review", "released"]
Role = Literal["developer", "team lead"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    prepare_database()
    yield


app = FastAPI(title="Release tracker", version=VERSION, lifespan=lifespan)
# The sign-in cookie is signed with this key, so nobody can forge one. It lasts
# 8 hours, and other websites cannot make the browser send it.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_KEY") or secrets.token_hex(),
    max_age=8 * 60 * 60,
    same_site="strict",
)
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


class SignIn(BaseModel):
    username: str = Field(max_length=30)
    password: str = Field(max_length=200)


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-z0-9._-]+$")
    password: str = Field(min_length=12, max_length=200)
    role: Role


class NewPassword(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    username: str
    release_id: int
    release_title: str
    field: str
    old_value: str
    new_value: str
    changed_at: datetime


def signed_in_user(request: Request, db: Database) -> User:
    user = db.get(User, request.session.get("user_id", 0))
    if user is None:
        raise HTTPException(401, "Please sign in")
    return user


SignedIn = Annotated[User, Depends(signed_in_user)]


def team_lead(user: SignedIn) -> User:
    if user.role != "team lead":
        raise HTTPException(403, "Only a team lead can do this")
    return user


@app.exception_handler(401)
async def ask_to_sign_in(request: Request, error: HTTPException):
    """Send people to the sign-in page, but give the API a plain error."""
    if request.url.path.startswith("/api/"):
        return await http_exception_handler(request, error)
    return RedirectResponse("/login", status_code=303)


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
def dashboard(request: Request, db: Database, user: SignedIn):
    deployments = list_deployments(db, user)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "version": VERSION,
            "user": user,
            "releases": list_releases(db, user),
            "deployments": deployments[:10],
            "metrics": delivery_metrics(deployments, now()),
            "types": ReleaseType.__args__,
            "statuses": ReleaseStatus.__args__,
        },
    )


@app.get("/history", response_class=HTMLResponse, include_in_schema=False)
def history(request: Request, db: Database, user: SignedIn):
    page = {"version": VERSION, "user": user, "changes": list_changes(db, user)}
    return templates.TemplateResponse(request, "history.html", page)


@app.get("/account", response_class=HTMLResponse, include_in_schema=False)
def account(request: Request, db: Database, user: SignedIn):
    people = db.scalars(select(User).order_by(User.username)).all()
    page = {"version": VERSION, "user": user, "people": people, "roles": Role.__args__}
    return templates.TemplateResponse(request, "account.html", page)


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"version": VERSION, "user": None})


@app.post("/api/login", status_code=204)
def sign_in(details: SignIn, request: Request, db: Database):
    user = db.scalar(select(User).where(User.username == details.username))
    if not password_matches(details.password, user.password_hash if user else NO_SUCH_USER):
        raise HTTPException(401, "Wrong username or password")
    request.session["user_id"] = user.id


@app.post("/api/logout", status_code=204)
def sign_out(request: Request):
    request.session.clear()


@app.post("/api/password", status_code=204)
def change_password(passwords: NewPassword, db: Database, user: SignedIn):
    if not password_matches(passwords.current_password, user.password_hash):
        raise HTTPException(403, "Your current password is wrong")
    user.password_hash = hash_password(passwords.new_password)
    db.commit()


@app.post("/api/users", status_code=201, dependencies=[Depends(team_lead)])
def add_user(new: NewUser, db: Database):
    user = User(username=new.username, role=new.role, password_hash=hash_password(new.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That username is taken") from None
    return {"username": user.username, "role": user.role}


@app.get("/healthz")
def healthy():
    """The process is running."""
    return {"status": "ok", "version": VERSION}


@app.get("/readyz")
def ready(db: Database):
    """The app can reach its database, so it can take traffic."""
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


def record_change(db: Session, user: User, release: Release, field: str, old, new) -> None:
    """Add a line of history. It is saved together with the change, or not at all."""
    words = {True: "yes", False: "no"}
    db.add(
        Change(
            username=user.username,
            release_id=release.id,
            release_title=release.title,
            field=field.replace("_", " "),
            old_value=words.get(old, old),
            new_value=words.get(new, new),
        )
    )


@app.get("/api/changes", response_model=list[ChangeOut])
def list_changes(db: Database, user: SignedIn):
    """Team leads see everyone's changes. Developers see their own."""
    newest_first = select(Change).order_by(Change.id.desc()).limit(200)
    if user.role != "team lead":
        newest_first = newest_first.where(Change.username == user.username)
    return db.scalars(newest_first).all()


@app.get("/api/releases", response_model=list[ReleaseOut])
def list_releases(db: Database, user: SignedIn):
    return db.scalars(select(Release).order_by(Release.id.desc()).limit(200)).all()


@app.post("/api/releases", response_model=ReleaseOut, status_code=201)
def create_release(new: NewRelease, db: Database, user: SignedIn):
    release = Release(**new.model_dump())
    db.add(release)
    db.flush()  # Gives the release its id, which the history needs.
    record_change(db, user, release, "release", "", "created")
    db.commit()
    return release


@app.patch("/api/releases/{release_id}", response_model=ReleaseOut)
def update_release(release_id: int, change: ReleaseChange, db: Database, user: SignedIn):
    release = db.get(Release, release_id, with_for_update=True)
    if release is None:
        raise HTTPException(404, "Release not found")
    for field, value in change.model_dump(exclude_none=True).items():
        old_value = getattr(release, field)
        if value != old_value:
            setattr(release, field, value)
            record_change(db, user, release, field, old_value, value)
    if release.status == "released" and not (release.design_approved and release.frontend_approved):
        db.rollback()
        raise HTTPException(409, "Design and front end must both approve before release")
    db.commit()
    return release


@app.get("/api/deployments", response_model=list[DeploymentOut])
def list_deployments(db: Database, user: SignedIn):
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
def metrics(db: Database, user: SignedIn):
    return delivery_metrics(list_deployments(db, user), now())
