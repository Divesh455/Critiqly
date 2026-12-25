import uuid

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import select, update

from app.api.dependencies.auth import DB, CurrentUser
from app.api.routes.auth import get_valid_github_token
from app.core.errors import Conflict
from app.database.models import Repository, Workspace
from app.schemas.api import (
    GitHubRepoIn,
    GitHubRepoItem,
    RepositoryIn,
    RepositoryOut,
    WorkspaceIn,
    WorkspaceOut,
)
from app.services import repository_service as repos

router = APIRouter(tags=["workspaces"])


@router.post("/workspaces", status_code=201, response_model=WorkspaceOut)
def create_workspace(body: WorkspaceIn, user: CurrentUser, session: DB):
    workspace = Workspace(owner_id=user.id, name=body.name)
    session.add(workspace)
    session.commit()
    return workspace


@router.get("/workspaces", response_model=list[WorkspaceOut])
def list_workspaces(
    user: CurrentUser,
    session: DB,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return session.scalars(
        select(Workspace)
        .where(Workspace.owner_id == user.id)
        .order_by(Workspace.created_at)
        .limit(limit)
        .offset(offset)
    ).all()


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(workspace_id: uuid.UUID, user: CurrentUser, session: DB):
    return repos.owned_workspace(session, user.id, workspace_id)


@router.get("/workspaces/{workspace_id}/repositories", response_model=list[RepositoryOut])
def list_repositories(workspace_id: uuid.UUID, user: CurrentUser, session: DB):
    repos.owned_workspace(session, user.id, workspace_id)
    return session.scalars(
        select(Repository)
        .where(Repository.workspace_id == workspace_id)
        .order_by(Repository.created_at)
        .limit(100)
    ).all()


@router.post(
    "/workspaces/{workspace_id}/repositories", status_code=201, response_model=RepositoryOut
)
def add_repository(workspace_id: uuid.UUID, body: RepositoryIn, user: CurrentUser, session: DB):
    repos.owned_workspace(session, user.id, workspace_id)
    repos.resolve_root(user.id, body.path)
    if bool(body.github_owner) != bool(body.github_repo):
        raise Conflict("Provide both GitHub owner and repository name, or leave both empty")
    repo = Repository(
        workspace_id=workspace_id,
        name=body.name,
        relative_path=body.path,
        github_owner=body.github_owner,
        github_repo=body.github_repo,
    )
    session.add(repo)
    session.commit()
    return repo


@router.get("/github/repos", response_model=list[GitHubRepoItem])
def browse_github_repos(user: CurrentUser, session: DB):
    user_token = get_valid_github_token(session, user)
    if not user.github_login and not user_token:
        raise Conflict("Sign in with a GitHub account to browse your repositories")
    return repos.list_user_github_repos(user.github_login or "", user_token=user_token)


@router.post(
    "/workspaces/{workspace_id}/repositories/github",
    status_code=201,
    response_model=RepositoryOut,
)
def import_github_repository(
    workspace_id: uuid.UUID,
    body: GitHubRepoIn,
    background: BackgroundTasks,
    user: CurrentUser,
    session: DB,
):
    repos.owned_workspace(session, user.id, workspace_id)
    owner, repo_name = repos.parse_github_repo(body.repo, default_owner=user.github_login)
    user_token = get_valid_github_token(session, user)
    meta = repos.fetch_github_repo_metadata(owner, repo_name, user_token=user_token)
    existing = session.scalar(
        select(Repository).where(
            Repository.workspace_id == workspace_id,
            (Repository.github_repo_id == meta["github_repo_id"])
            | (
                (Repository.github_owner == meta["github_owner"])
                & (Repository.github_repo == meta["github_repo"])
            ),
        )
    )
    if existing is not None:
        raise Conflict(f"{meta['repository_full_name']} is already added")
    # Phase 3: indexing clones into a temporary workspace and deletes it in finally:
    # so we no longer leave a permanent clone sitting on disk.
    repo = Repository(
        workspace_id=workspace_id,
        provider="github",
        name=meta["repository_full_name"],
        relative_path=f"github:{meta['github_repo_id']}",
        github_repo_id=meta["github_repo_id"],
        github_owner=meta["github_owner"],
        github_repo=meta["github_repo"],
        repository_full_name=meta["repository_full_name"],
        default_branch=meta["default_branch"],
        is_private=meta["is_private"],
        index_status="indexing" if body.auto_index else "not_indexed",
    )
    session.add(repo)
    session.commit()
    session.refresh(repo)
    if body.auto_index:
        background.add_task(repos.run_index, repo.id, user.id)
    return repo


@router.get("/repositories/{repository_id}", response_model=RepositoryOut)
def get_repository(repository_id: uuid.UUID, user: CurrentUser, session: DB):
    return repos.owned_repository(session, user.id, repository_id)


@router.delete("/repositories/{repository_id}", status_code=204)
def delete_repository(repository_id: uuid.UUID, user: CurrentUser, session: DB):
    repos.delete_repository_completely(session, user.id, repository_id)


@router.post("/repositories/{repository_id}/index", status_code=202, response_model=RepositoryOut)
def start_index(
    repository_id: uuid.UUID, background: BackgroundTasks, user: CurrentUser, session: DB
):
    repo = repos.owned_repository(session, user.id, repository_id)
    changed = session.execute(
        update(Repository)
        .where(Repository.id == repository_id, Repository.index_status != "indexing")
        .values(index_status="indexing", index_error=None)
    ).rowcount
    if not changed:
        raise Conflict("Indexing is already running")
    session.commit()
    session.refresh(repo)
    background.add_task(repos.run_index, repo.id, user.id)
    return repo


@router.post("/repositories/{repository_id}/reindex", status_code=202, response_model=RepositoryOut)
def reindex(repository_id: uuid.UUID, background: BackgroundTasks, user: CurrentUser, session: DB):
    return start_index(repository_id, background, user, session)


@router.get("/repositories/{repository_id}/status")
def repo_status(repository_id: uuid.UUID, user: CurrentUser, session: DB) -> dict:
    repo = repos.owned_repository(session, user.id, repository_id)
    return {
        "status": repo.index_status,
        "error": repo.index_error,
        "last_indexed_commit": repo.last_indexed_commit,
        "last_indexed_at": repo.last_indexed_at,
    }


@router.get("/repositories/{repository_id}/index-status")
def index_status(repository_id: uuid.UUID, user: CurrentUser, session: DB) -> dict:
    repo = repos.owned_repository(session, user.id, repository_id)
    return {"status": repo.index_status, "error": repo.index_error}
