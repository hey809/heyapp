"""v5.1 §9 — POST /api/links/resolve: "Reveal real destination" for the on-device link analyser (see app/links.py
for the SSRF rules). The apps tell the user: "Your Hey server will visit this link to see where it leads."""

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, status

from ..links import Refused, resolve_link
from ..models import User
from ..schemas import LinkResolveIn, LinkResolveOut
from ..security import current_user

router = APIRouter(prefix="/api/links", tags=["links"])


class UserRateLimiter:
    """Per account (not per IP: everyone behind one tunnel shares an address)."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many link checks. Wait a minute and try again.")
        q.append(now)


link_limit = UserRateLimiter(limit=10, window_seconds=60)


@router.post("/resolve", response_model=LinkResolveOut)
async def resolve(body: LinkResolveIn, me: User = Depends(current_user)):
    """Follows up to 5 redirects and answers `{"final_url","hops":[…],"status","error"}`. 400 for a link that
    can't be checked at all (not http/https, user@host, unusual port, private or local address); a redirect into a
    private address stops the chain with `error` set and `status: null` (that hop is never visited)."""
    link_limit.check(me.id)
    try:
        return LinkResolveOut(**await resolve_link(body.url))
    except Refused as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
