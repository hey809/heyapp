"""v5.1 §9 — POST /api/links/resolve: "Reveal real destination" for the on-device link analyser (see app/links.py
for the SSRF rules). The apps tell the user: "Your Hey server will visit this link to see where it leads."""

from fastapi import APIRouter, Depends, HTTPException, status

from ..links import Refused, resolve_link
from ..models import User
from ..schemas import LinkResolveIn, LinkResolveOut
from ..security import UserRateLimiter, current_user

router = APIRouter(prefix="/api/links", tags=["links"])


# Per account (not per IP: everyone behind one tunnel shares an address). v8.0: the shared limiter from
# app/security.py, which forgets idle accounts; this module used to carry its own copy that never did.
link_limit = UserRateLimiter(limit=10, window_seconds=60, message="Too many link checks. Wait a minute and try again.", name="link")


@router.post("/resolve", response_model=LinkResolveOut)
async def resolve(body: LinkResolveIn, me: User = Depends(current_user)):
    """Follows up to 5 redirects and answers `{"final_url","hops":[…],"status","error"}`. 400 for a link that
    can't be checked at all (not http/https, user@host, unusual port, private or local address); a redirect into a
    private address stops the chain with `error` set and `status: null` (that hop is never visited)."""
    await link_limit.acheck(me.id)
    try:
        return LinkResolveOut(**await resolve_link(body.url))
    except Refused as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
