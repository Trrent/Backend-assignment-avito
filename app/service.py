import random
from collections import Counter
from typing import Iterable, List, Optional, Set

from app.models import (
    ErrorCode,
    PRStatus,
    PullRequest,
    PullRequestShort,
    ReassignResponse,
    ServiceError,
    StatsResponse,
    Team,
    TeamMember,
    User,
    UserReviewResponse,
    utc_now,
)


class ReviewerAssignmentService:
    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self._rng = rng or random.Random()
        self._teams: dict[str, Team] = {}
        self._users: dict[str, User] = {}
        self._pull_requests: dict[str, PullRequest] = {}

    def add_team(self, team_name: str, members: List[TeamMember]) -> Team:
        if team_name in self._teams:
            raise ServiceError(400, ErrorCode.TEAM_EXISTS, "team_name already exists")

        created_members: List[TeamMember] = []
        for member in members:
            user = User(
                user_id=member.user_id,
                username=member.username,
                team_name=team_name,
                is_active=member.is_active,
            )
            self._users[member.user_id] = user
            created_members.append(TeamMember(**user.model_dump(exclude={"team_name"})))

        team = Team(team_name=team_name, members=created_members)
        self._teams[team_name] = team
        return team

    def get_team(self, team_name: str) -> Team:
        team = self._teams.get(team_name)
        if not team:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")
        return self._rebuild_team(team_name)

    def set_user_active(self, user_id: str, is_active: bool) -> User:
        user = self._users.get(user_id)
        if not user:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")

        updated = user.model_copy(update={"is_active": is_active})
        self._users[user_id] = updated
        return updated

    def create_pull_request(self, pull_request_id: str, pull_request_name: str, author_id: str) -> PullRequest:
        if pull_request_id in self._pull_requests:
            raise ServiceError(409, ErrorCode.PR_EXISTS, "PR id already exists")

        author = self._users.get(author_id)
        if not author:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")

        if author.team_name not in self._teams:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")

        assigned_reviewers = self._select_reviewers(
            candidates=self._active_team_members(author.team_name),
            excluded_user_ids={author_id},
            limit=2,
        )
        pull_request = PullRequest(
            pull_request_id=pull_request_id,
            pull_request_name=pull_request_name,
            author_id=author_id,
            status=PRStatus.OPEN,
            assigned_reviewers=assigned_reviewers,
            createdAt=utc_now(),
            mergedAt=None,
        )
        self._pull_requests[pull_request_id] = pull_request
        return pull_request

    def merge_pull_request(self, pull_request_id: str) -> PullRequest:
        pull_request = self._get_pull_request(pull_request_id)
        if pull_request.status == PRStatus.MERGED:
            return pull_request

        merged = pull_request.model_copy(update={"status": PRStatus.MERGED, "mergedAt": utc_now()})
        self._pull_requests[pull_request_id] = merged
        return merged

    def reassign_reviewer(self, pull_request_id: str, old_user_id: str) -> ReassignResponse:
        pull_request = self._get_pull_request(pull_request_id)
        if pull_request.status == PRStatus.MERGED:
            raise ServiceError(409, ErrorCode.PR_MERGED, "cannot reassign on merged PR")

        if old_user_id not in pull_request.assigned_reviewers:
            raise ServiceError(409, ErrorCode.NOT_ASSIGNED, "reviewer is not assigned to this PR")

        old_user = self._users.get(old_user_id)
        if not old_user:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")

        excluded = set(pull_request.assigned_reviewers)
        excluded.add(pull_request.author_id)
        replacements = self._select_reviewers(
            candidates=self._active_team_members(old_user.team_name),
            excluded_user_ids=excluded,
            limit=1,
        )
        if not replacements:
            raise ServiceError(409, ErrorCode.NO_CANDIDATE, "no active replacement candidate in team")

        new_user_id = replacements[0]
        updated_reviewers = [new_user_id if user_id == old_user_id else user_id for user_id in pull_request.assigned_reviewers]
        updated_pr = pull_request.model_copy(update={"assigned_reviewers": updated_reviewers})
        self._pull_requests[pull_request_id] = updated_pr
        return ReassignResponse(pr=updated_pr, replaced_by=new_user_id)

    def get_user_reviews(self, user_id: str) -> UserReviewResponse:
        if user_id not in self._users:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")

        prs = [
            PullRequestShort(
                pull_request_id=pr.pull_request_id,
                pull_request_name=pr.pull_request_name,
                author_id=pr.author_id,
                status=pr.status,
            )
            for pr in self._pull_requests.values()
            if user_id in pr.assigned_reviewers
        ]
        return UserReviewResponse(user_id=user_id, pull_requests=prs)

    def get_stats(self) -> StatsResponse:
        assignments_by_user: Counter[str] = Counter()
        assignments_by_pr: dict[str, int] = {}

        for pr in self._pull_requests.values():
            assignments_by_pr[pr.pull_request_id] = len(pr.assigned_reviewers)
            assignments_by_user.update(pr.assigned_reviewers)

        return StatsResponse(
            assignments_by_user=dict(assignments_by_user),
            assignments_by_pr=assignments_by_pr,
        )

    def _get_pull_request(self, pull_request_id: str) -> PullRequest:
        pull_request = self._pull_requests.get(pull_request_id)
        if not pull_request:
            raise ServiceError(404, ErrorCode.NOT_FOUND, "resource not found")
        return pull_request

    def _rebuild_team(self, team_name: str) -> Team:
        members = [
            TeamMember(user_id=user.user_id, username=user.username, is_active=user.is_active)
            for user in self._users.values()
            if user.team_name == team_name
        ]
        return Team(team_name=team_name, members=members)

    def _active_team_members(self, team_name: str) -> Iterable[User]:
        return [user for user in self._users.values() if user.team_name == team_name and user.is_active]

    def _select_reviewers(
        self,
        candidates: Iterable[User],
        excluded_user_ids: Set[str],
        limit: int,
    ) -> List[str]:
        available = sorted(
            [user.user_id for user in candidates if user.user_id not in excluded_user_ids]
        )
        if not available:
            return []

        sample_size = min(limit, len(available))
        return self._rng.sample(available, k=sample_size)
