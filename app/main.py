from typing import Dict

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.models import (
    AddTeamResponse,
    ErrorDetails,
    ErrorResponse,
    PullRequestResponse,
    ReassignResponse,
    ServiceError,
    StatsResponse,
    Team,
    UpdateUserResponse,
    UserReviewResponse,
)
from app.service import ReviewerAssignmentService


class SetIsActiveRequest(BaseModel):
    user_id: str
    is_active: bool


class CreatePullRequestRequest(BaseModel):
    pull_request_id: str
    pull_request_name: str
    author_id: str


class MergePullRequestRequest(BaseModel):
    pull_request_id: str


class ReassignReviewerRequest(BaseModel):
    pull_request_id: str
    old_user_id: str


app = FastAPI(title="PR Reviewer Assignment Service", version="1.0.0")
service = ReviewerAssignmentService()


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(error=ErrorDetails(code=exc.code, message=exc.message)).model_dump(mode="json"),
    )


@app.post("/team/add", response_model=AddTeamResponse, status_code=201)
async def add_team(team: Team) -> AddTeamResponse:
    return AddTeamResponse(team=service.add_team(team.team_name, team.members))


@app.get("/team/get", response_model=Team)
async def get_team(team_name: str = Query(...)) -> Team:
    return service.get_team(team_name)


@app.post("/users/setIsActive", response_model=UpdateUserResponse)
async def set_is_active(payload: SetIsActiveRequest) -> UpdateUserResponse:
    return UpdateUserResponse(user=service.set_user_active(payload.user_id, payload.is_active))


@app.post("/pullRequest/create", response_model=PullRequestResponse, status_code=201)
async def create_pull_request(payload: CreatePullRequestRequest) -> PullRequestResponse:
    return PullRequestResponse(
        pr=service.create_pull_request(
            payload.pull_request_id,
            payload.pull_request_name,
            payload.author_id,
        )
    )


@app.post("/pullRequest/merge", response_model=PullRequestResponse)
async def merge_pull_request(payload: MergePullRequestRequest) -> PullRequestResponse:
    return PullRequestResponse(pr=service.merge_pull_request(payload.pull_request_id))


@app.post("/pullRequest/reassign", response_model=ReassignResponse)
async def reassign_reviewer(payload: ReassignReviewerRequest) -> ReassignResponse:
    return service.reassign_reviewer(payload.pull_request_id, payload.old_user_id)


@app.get("/users/getReview", response_model=UserReviewResponse)
async def get_user_review(user_id: str = Query(...)) -> UserReviewResponse:
    return service.get_user_reviews(user_id)


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/stats", response_model=StatsResponse)
async def stats() -> StatsResponse:
    return service.get_stats()
