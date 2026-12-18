"""Country detection (from Cloudflare headers) and country list for the app's country picker."""

from fastapi import APIRouter, Request

from ..countries import COUNTRIES, country_for_iso

router = APIRouter(prefix="/api", tags=["geo"])


@router.get("/geo")
async def geo(request: Request):
    """Detect the caller's country from the CF-IPCountry header (Cloudflare sets this).
    Returns {"country": "IN", "dial_code": "+91"} or {"country": null, "dial_code": null}."""
    cf_country = request.headers.get("CF-IPCountry")
    if cf_country:
        result = country_for_iso(cf_country)
        if result:
            return result
    # Fallback: try X-Forwarded-For but we can't do GeoIP without a database, so just return null.
    return {"country": None, "dial_code": None}


@router.get("/countries")
async def countries():
    """Full list of countries with ISO code and dial code, for the app's country picker."""
    return COUNTRIES
