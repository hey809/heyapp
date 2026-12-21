import re
import unicodedata
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

VisibilityLevel = Literal["everyone", "connections", "nobody"]


# Night 3 (N3-2): how deep a request body may nest. Every body a Hey client sends is at most three levels deep (a
# report: body → messages → item; a send: body → envelopes → envelope), so this is generous.
MAX_JSON_DEPTH = 32
TOO_DEEP = "That request is nested too deeply."


def _scan(value) -> str | None:
    """'nul' if a string anywhere in `value` holds U+0000, 'deep' if it nests past MAX_JSON_DEPTH, else None.

    Night 3 (N3-2): iterative. It used to recurse once per level, so `[[[[…]]]]` 5000 deep — still valid JSON, and
    only 10 KB — raised RecursionError: a 500 with a 2,500-line traceback in the log, on endpoints with no rate limit."""
    stack = [(value, 0)]
    while stack:
        v, depth = stack.pop()
        if isinstance(v, str):
            if "\x00" in v:
                return "nul"
            continue
        if isinstance(v, (dict, list, tuple)):
            if depth >= MAX_JSON_DEPTH:
                return "deep"
            items = [x for kv in v.items() for x in kv] if isinstance(v, dict) else v
            stack.extend((x, depth + 1) for x in items)
    return None


def _has_nul(value) -> bool:
    return _scan(value) == "nul"


class Strict(BaseModel):
    model_config = {"extra": "forbid"}

    @model_validator(mode="before")
    @classmethod
    def _no_nul(cls, data):
        """Night 2: PostgreSQL can't store U+0000 (a bare 500 there; SQLite stored it). No app sends one, so every
        request body refuses it, nested fields included. tests/test_nul_bytes_n2.py."""
        problem = _scan(data)
        if problem == "deep":
            raise ValueError(TOO_DEEP)
        if problem == "nul":
            raise ValueError("Something you sent contains a character that isn't allowed (U+0000). Remove it and try again.")
        return data


# Night 2: every integer column is `Integer` — int4 on PostgreSQL. A number a client sends that the column can't hold
# is refused here (422 with a sentence) instead of reaching the driver: SQLite raised OverflowError past 64 bits (a
# 500) and asyncpg past 32 (answered as "database down", 503). tests/test_int_range_n2.py.
INT32_MAX = 2**31 - 1


# ---- Night 3 (N3-5): text other people see ----------------------------------------------------------------------
# A display name holding U+202E (RIGHT-TO-LEFT OVERRIDE) renders backwards, so "\u202eRekab Ylime" shows as someone
# else's name; zero-width characters make a string that looks identical to another person's and isn't. Names, the
# profile lines under them, group names and linked-device names are cleaned before they are stored: invisible format
# characters (Unicode category Cf) and control characters go; in one-line fields odd spaces become a plain space and
# runs of spaces become one (a bio keeps its line breaks, tabs and spacing). Stripped rather than refused, because some keyboards insert direction marks by themselves.
#
# Kept: ZWJ / ZWNJ between two non-ASCII characters — Devanagari, Malayalam and other Indic scripts need them to
# write a name correctly, and emoji sequences (👩‍👩‍👧) are joined with ZWJ. Between Latin letters they are invisible
# and go. Tag characters stay only inside an emoji flag sequence (they follow U+1F3F4).
_JOINERS = {"\u200c", "\u200d"}
_BLANK_LETTERS = {"\u115f", "\u1160", "\u3164", "\uffa0", "\u2800"}  # Hangul fillers, braille blank: letters that show nothing


def clean_text(value: str, *, multiline: bool = False) -> str:
    out: list[str] = []
    chars = list(value)
    for i, ch in enumerate(chars):
        cat = unicodedata.category(ch)
        if ch in _JOINERS:
            prev = out[-1] if out else ""
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if prev and nxt and not prev.isascii() and not nxt.isascii() and not prev.isspace() and not nxt.isspace():
                out.append(ch)
            continue
        if 0xE0020 <= ord(ch) <= 0xE007F:  # tag characters: only right after the black flag or another tag
            if out and (out[-1] == "\U0001F3F4" or 0xE0020 <= ord(out[-1]) <= 0xE007F):
                out.append(ch)
            continue
        if ch in "\n\t" and multiline:  # a bio keeps its lines and tabs as written
            out.append(ch)
            continue
        if cat in ("Cf", "Cs", "Co", "Cn") or ch in _BLANK_LETTERS:
            continue
        if cat == "Cc" or cat in ("Zs", "Zl", "Zp"):
            out.append(" ")
            continue
        out.append(ch)
    text = "".join(out)
    if multiline:
        return text.strip()  # only what was invisible is gone; spacing is the writer's
    return re.sub(r" {2,}", " ", text).strip()


NOTHING_VISIBLE = "That name has nothing visible in it. Type it with letters you can see."


def _clean_line(value: str | None) -> str | None:
    return None if value is None else clean_text(value)


def _clean_name(value: str | None) -> str | None:
    """A name that must not end up empty (a person's or a group's)."""
    if value is None:
        return None
    text = clean_text(value)
    if not text:
        raise ValueError(NOTHING_VISIBLE)
    return text


# ---- Night 3 (N3-6): a profile website is a web address -----------------------------------------------------------
# Every client turns it into a link. "javascript:…", "data:…", "file:…" or "hey://link/…" there is a script, a page or
# an app action one tap away on a stranger's profile.
_WEB_SCHEME = re.compile(r"^https?://[^\s/?#]+\S*$", re.IGNORECASE)
# host:port needs a dot in the host: "javascript:1/alert(1)" has the shape of host:port/path and is a script.
_HOST_PORT = re.compile(r"^[^\s/:?#@]+\.[^\s/:?#@]+:\d{1,5}(?:[/?#]\S*)?$")
NOT_A_WEBSITE = "Enter a web address, like example.com or https://example.com."


def _check_website(value: str | None) -> str | None:
    if value is None:
        return None
    text = clean_text(value)
    if not text:
        return ""
    if any(ch.isspace() for ch in text):
        raise ValueError(NOT_A_WEBSITE)
    if "://" in text or ":" in text.split("/", 1)[0]:
        # A scheme, or something before the first "/" with a colon in it: only http(s), or host:port.
        if not (_WEB_SCHEME.match(text) or _HOST_PORT.match(text)):
            raise ValueError(NOT_A_WEBSITE)
    return text


# ---- auth / profile --------------------------------------------------------------

class StartIn(Strict):
    phone: str = Field(min_length=6, max_length=24)
    # 7.3 F: which button the person pressed. Absent = 7.2 behaviour (the server says nothing either way).
    # "login" on a free number -> 404; "signup" on a taken one -> 409. Nothing else is ever disclosed (SEC-011).
    intent: Literal["login", "signup"] | None = None


class StartOut(BaseModel):
    phone: str
    is_new: bool
    demo_code: str | None = None  # only when DEMO_OTP=true and HEY_ENV=development

    def model_dump(self, **kwargs) -> dict:
        d = super().model_dump(**kwargs)
        if d.get("demo_code") is None:
            d.pop("demo_code", None)
        return d


class VerifyIn(Strict):
    phone: str = Field(min_length=6, max_length=24)
    code: str = Field(min_length=4, max_length=8)
    # 8.0 A: the version string of the Terms/Privacy the app showed next to its (unticked) checkbox — the value of
    # `terms` from GET /api/legal/version. Recorded on the account as `terms_accepted_version` + `terms_accepted_at`.
    # Optional, because 7.x apps are still installed and must keep signing in; they simply record no acceptance.
    # Must not be blank or whitespace (422), and is capped at the column's 32 characters.
    terms_version: str | None = Field(default=None, min_length=1, max_length=32, pattern=r"^\S(.*\S)?$")


class MeOut(BaseModel):
    id: str
    phone: str
    name: str
    username: str | None
    headline: str
    bio: str
    company: str
    title: str
    location: str
    website: str
    has_avatar: bool
    face_verified: bool
    id_verified: bool
    verified: bool
    profile_complete: bool
    read_receipts: bool
    discoverable: bool
    alias: str | None
    alias_enabled: bool
    sos_wiped_at: datetime | None = None  # v5.1: when an emergency wipe last ran ("Your emergency wipe ran on …")
    # v6.1 privacy visibility settings
    profile_photo_visibility: VisibilityLevel = "everyone"
    last_seen_visibility: VisibilityLevel = "everyone"
    about_visibility: VisibilityLevel = "everyone"
    # v7.1: date of birth. Only ever in MeOut (the person's own profile) — no schema other people receive has it.
    dob: date | None = None
    # v8.0 A: false when the account never accepted the Terms/Privacy, or accepted a version that is no longer the
    # one GET /api/legal/version serves. The app shows its one-screen "We've updated our Terms" with the same
    # unticked checkbox before letting the person continue, then signs the new version in on the next
    # POST /api/auth/verify. True means there is nothing to show.
    terms_current: bool = False


class AuthOut(BaseModel):
    token: str
    user: MeOut


class MePatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    username: str | None = Field(default=None, min_length=3, max_length=32)
    headline: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=2000)
    company: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=100)
    website: str | None = Field(default=None, max_length=200)
    face_verified: bool | None = None
    read_receipts: bool | None = None
    discoverable: bool | None = None
    # v6.1 privacy visibility settings
    profile_photo_visibility: VisibilityLevel | None = None
    last_seen_visibility: VisibilityLevel | None = None
    about_visibility: VisibilityLevel | None = None
    # v7.1: "YYYY-MM-DD"; age must be 13..120 (422 otherwise). Changing it after ID verification takes the badge.
    dob: date | None = None

    # Night 3 (N3-5, N3-6): what other people see is cleaned of invisible and direction-changing characters, and the
    # website has to be a web address.
    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))
    _lines = field_validator("headline", "company", "title", "location")(classmethod(lambda cls, v: _clean_line(v)))
    _bio = field_validator("bio")(classmethod(lambda cls, v: None if v is None else clean_text(v, multiline=True)))
    _site = field_validator("website")(classmethod(lambda cls, v: _check_website(v)))


class UsernameCheck(BaseModel):
    username: str
    available: bool
    reason: str | None = None


# ---- v8.0 A: the Terms / Privacy consent -------------------------------------------------------------------

class TermsAcceptIn(Strict):
    """POST /api/legal/accept — the re-consent path for an app that is ALREADY signed in when a new version comes
    out (/auth/verify only runs at sign-in). Same string as `VerifyIn.terms_version`."""

    terms_version: str = Field(min_length=1, max_length=32, pattern=r"^\S(.*\S)?$")


class TermsAcceptOut(BaseModel):
    ok: bool
    terms_current: bool  # true unless the app sent a version that is not the one being served
    terms: str  # the version the server is serving right now


# ---- alias (public invite code + QR) -------------------------------------------------

class AliasOut(BaseModel):
    alias: str
    enabled: bool
    qr_text: str  # what the QR code contains
    rotated_at: datetime | None


class AliasPatch(Strict):
    enabled: bool


# ---- people / requests -----------------------------------------------------------------

Relation = Literal["none", "outgoing", "incoming", "connected", "blocked"]


class PersonOut(BaseModel):
    id: str
    name: str
    username: str | None
    headline: str
    company: str
    title: str
    verified: bool
    has_avatar: bool
    online: bool
    relation: Relation
    request_id: str | None = None
    last_seen: datetime | None = None


class ProfileOut(PersonOut):
    bio: str
    location: str
    website: str
    pair_alias: str | None = None  # only while connected
    connected_at: datetime | None = None
    member_since: datetime


class RequestIn(Strict):
    to: str | None = None  # user id (from People search)
    alias: str | None = None  # or someone's invite alias (typed or scanned from QR)


class RequestOut(BaseModel):
    id: str
    person: PersonOut
    via: str
    created_at: datetime


class RequestsOut(BaseModel):
    incoming: list[RequestOut]
    outgoing: list[RequestOut]


# ---- permissions / contacts / messages -----------------------------------------------------

class PolicyOut(BaseModel):
    allow_messages: bool = True
    allow_images: bool = True
    allow_files: bool = True
    allow_audio: bool = True
    allow_video: bool = True
    allow_voice_calls: bool = True
    allow_video_calls: bool = True
    require_face: bool = False


class PolicyPatch(Strict):
    allow_messages: bool | None = None
    allow_images: bool | None = None
    allow_files: bool | None = None
    allow_audio: bool | None = None
    allow_video: bool | None = None
    allow_voice_calls: bool | None = None
    allow_video_calls: bool | None = None
    require_face: bool | None = None


class PermissionsOut(BaseModel):
    mine: PolicyOut  # what I allow them
    theirs: PolicyOut  # what they allow me


class ContactOut(BaseModel):
    id: str
    name: str
    username: str | None
    headline: str
    company: str
    title: str
    verified: bool
    has_avatar: bool
    online: bool
    last_seen: datetime | None
    connected_at: datetime
    via: str
    pair_alias: str | None
    mine: PolicyOut
    theirs: PolicyOut


MessageKind = Literal["text", "image", "viewonce", "file", "audio", "video"]

# base64url without padding: 32 bytes → 43 chars, 24 bytes → 32 chars, 64 bytes → 86 chars
B64U = r"^[A-Za-z0-9_-]+$"
Key32 = Field(min_length=43, max_length=43, pattern=B64U)
Sig64 = Field(min_length=86, max_length=86, pattern=B64U)
Nonce24 = Field(min_length=32, max_length=32, pattern=B64U)


# Wave 3: optional idempotency key for a send (e.g. a UUID made once per message and kept across retries).
def _client_id():
    return Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
DEDUPE_HOURS = 24


class EnvelopeIn(Strict):
    """One encrypted copy of a message for one device (PROTOCOL.md §2). The server never opens it."""
    dev: str = Field(min_length=1, max_length=32)  # recipient device id
    from_dev: str = Field(min_length=1, max_length=32)  # the sending device (must be the caller's device)
    eph: str = Key32  # sender's ephemeral X25519 public key
    spk: int = Field(ge=1, le=INT32_MAX)  # recipient's prekey id that was used
    n: str = Nonce24  # nonce
    c: str = Field(min_length=1, max_length=65536, pattern=B64U)  # ciphertext (with its 16-byte tag)


class EnvelopeOut(BaseModel):
    dev: str
    from_dev: str
    eph: str
    spk: int
    n: str
    c: str


class MessageIn(Strict):
    """v5: no `text`. The content travels in one envelope per active device of the recipient and of the sender."""
    to: str
    kind: MessageKind
    attachment_id: str | None = None
    envelopes: list[EnvelopeIn] = Field(default_factory=list, max_length=500)
    deliver_at: datetime | None = None  # v5.1: send later (1 minute .. 7 days ahead); hidden from the recipient until then
    client_id: str | None = _client_id()  # wave 3: the app's own id for this message; a retry with it is not stored twice


class MessageOut(BaseModel):
    id: int
    sender_id: str
    recipient_id: str
    kind: str
    text: str | None = None  # always null since v5 (kept for old clients)
    envelope: EnvelopeOut | None = None  # the copy for the requesting device; null if there is none for it
    attachment_id: str | None
    filename: str | None = None
    size: int = 0
    duration_ms: int = 0
    created_at: datetime
    read: bool
    opened: bool
    deleted: bool = False
    flag: str | None = None  # 7.3: "camera" (a phone was pointed at this view-once photo) | "screenshot"
    expires_at: datetime | None = None  # v5.1 disappearing messages: gone from the server (and every device) after this
    scheduled: bool = False  # v5.1: not delivered yet (only the sender ever sees it)
    deliver_at: datetime | None = None  # v5.1: when a scheduled message will be delivered


class DisappearingIn(Strict):
    seconds: Literal[0, 300, 3600, 86400, 604800]


class PinOut(BaseModel):
    ok: bool = True
    pinned_message_id: int | None


class ScheduledOut(BaseModel):
    """One of my pending scheduled messages (GET /api/messages/scheduled)."""
    id: int
    chat: Literal["direct", "group"]
    to: str | None = None  # direct: the recipient
    group_id: str | None = None  # group: the group
    kind: str
    envelope: EnvelopeOut | None = None  # the copy for the requesting device (to show a preview)
    attachment_id: str | None = None
    created_at: datetime
    deliver_at: datetime


# ---- v5.1 emergency wipe (SOS) ---------------------------------------------------------------

class SosIn(Strict):
    after_seconds: Literal[0, 86400, 259200, 604800, 1209600, 2592000]


class SosOut(BaseModel):
    after_seconds: int  # 0 = off
    last_sent_at: datetime | None
    wipe_at: datetime | None  # null when off
    warned: bool  # the sos_warning was sent for the current period


class WipeIn(Strict):
    confirm: Literal["WIPE"]


# ---- v5.1 link analyser ------------------------------------------------------------------

class LinkResolveIn(Strict):
    url: str = Field(min_length=1, max_length=2048)


class LinkResolveOut(BaseModel):
    final_url: str  # where the chain ends (or the hop Hey refused to visit)
    hops: list[str]  # every URL in the chain, in order, starting with the one asked about
    status: int | None  # HTTP status of the last response; null if the last hop wasn't visited
    error: str | None = None  # why the chain stopped early (private address, too many redirects, unreachable …)


class ReadIn(Strict):
    with_user: str
    up_to: int = Field(le=INT32_MAX)


class ConversationOut(BaseModel):
    contact: ContactOut
    last_message: MessageOut | None
    unread: int
    disappearing_seconds: int = 0  # v5.1
    pinned_message_id: int | None = None  # v5.1


# ---- calls -------------------------------------------------------------------------------

class CallIn(Strict):
    to: str
    kind: Literal["audio", "video"]


class CallOut(BaseModel):
    id: str
    caller_id: str
    callee_id: str
    kind: str
    status: str
    created_at: datetime
    answered_at: datetime | None
    ended_at: datetime | None
    person: PersonOut | None = None  # the other party (history)
    incoming: bool = False


class IceServer(BaseModel):
    urls: list[str]
    username: str | None = None
    credential: str | None = None


# ---- linked devices ----------------------------------------------------------------------------

class LinkStartIn(Strict):
    """PROTOCOL.md §4.2: the device makes its keys first and sends the public parts with the link request.
    The key fields are optional only for old clients: a link started without keys creates a device that can
    never become active (it gets no envelopes and cannot send)."""
    name: str = Field(default="Web", max_length=80)
    kind: str = Field(default="web", max_length=16)
    sign_pk: str | None = Field(default=None, min_length=43, max_length=43, pattern=B64U)
    spk_id: int | None = Field(default=None, ge=1, le=INT32_MAX)
    spk_pk: str | None = Field(default=None, min_length=43, max_length=43, pattern=B64U)
    spk_sig: str | None = Field(default=None, min_length=86, max_length=86, pattern=B64U)

    # N3-5: the phone shows this name on its "Link this device?" screen — an attacker's QR must not be able to make it
    # read like something else. Empty after cleaning falls back to "Web" in the endpoint.
    _name = field_validator("name")(classmethod(lambda cls, v: clean_text(v)))


class LinkStartOut(BaseModel):
    link_id: str
    qr_text: str  # show this as a QR; the phone scans it
    expires_in: int


class LinkStatusOut(BaseModel):
    status: str  # pending | approved | used | expired
    token: str | None = None  # given once, when approved
    user: MeOut | None = None
    device_id: str | None = None  # this device's id (also in the token's `dev` claim)


class LinkPollIn(Strict):
    link_id: str = Field(min_length=1, max_length=32)


class LinkApproveIn(Strict):
    code: str = Field(max_length=200)  # the scanned QR text (or just the secret)


class DeviceOut(BaseModel):
    id: str
    name: str
    kind: str  # phone | web
    created_at: datetime
    last_seen: datetime | None
    current: bool = False
    active: bool = False  # certified by the account identity key: it receives envelopes and can send
    fingerprint: str | None = None  # base64url of H20("HeyFP/v1" || sign_pk); null if the device has no keys
    sign_pk: str | None = None


class LinkKeysOut(BaseModel):
    device_id: str
    sign_pk: str


class LinkApproveOut(DeviceOut):
    """The approved device. `keys` is what the phone needs to make the cert (null if the link carried no keys)."""
    keys: LinkKeysOut | None = None


# ---- end-to-end keys (PROTOCOL.md §4, §5.1) -----------------------------------------------------------------

class DeviceKeysIn(Strict):
    """POST /api/keys/device. The phone registers (kind "phone", `cert` made with its own key); a linked web
    device may call it with kind "web" only to refresh its prekey fields."""
    kind: Literal["phone", "web"] = "phone"
    name: str | None = Field(default=None, max_length=80)
    sign_pk: str = Key32
    spk_id: int = Field(ge=1, le=INT32_MAX)
    spk_pk: str = Key32
    spk_sig: str = Sig64
    cert: str | None = Field(default=None, min_length=86, max_length=86, pattern=B64U)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_line(v)))  # N3-5


class DeviceRegisterOut(BaseModel):
    device: DeviceOut
    token: str  # a fresh JWT carrying dev = this device id; the app replaces its token with it


class CertifyIn(Strict):
    device_id: str = Field(min_length=1, max_length=32)
    cert: str = Sig64


class PrekeyIn(Strict):
    spk_id: int = Field(ge=1, le=INT32_MAX)
    spk_pk: str = Key32
    spk_sig: str = Sig64


class DeviceBundle(BaseModel):
    device_id: str
    kind: str
    sign_pk: str
    cert: str
    spk_id: int
    spk_pk: str
    spk_sig: str


class BundleOut(BaseModel):
    user_id: str
    identity_pk: str | None  # the account identity (the phone's sign key); null until the phone registers
    devices: list[DeviceBundle]  # only active, certified devices


# ---- groups & communities ---------------------------------------------------------------------

class GroupIn(Strict):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    kind: Literal["group", "community"] = "group"
    parent_id: str | None = None  # a group inside a community
    members: list[str] = Field(default_factory=list)  # user ids (must be your connections)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))  # N3-5
    _desc = field_validator("description")(classmethod(lambda cls, v: clean_text(v, multiline=True)))


class GroupPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    disappearing_seconds: Literal[0, 300, 3600, 86400, 604800] | None = None  # v5.1, admins only

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))  # N3-5
    _desc = field_validator("description")(classmethod(lambda cls, v: None if v is None else clean_text(v, multiline=True)))


class GroupMemberOut(BaseModel):
    id: str
    name: str
    username: str | None
    headline: str = ""
    verified: bool
    has_avatar: bool
    role: str
    online: bool
    last_seen: datetime | None = None


class WorldUserOut(BaseModel):
    """Someone standing in a group's Fun Room (ephemeral; x/y are 0..1 across the room floor)."""
    id: str
    name: str
    verified: bool
    has_avatar: bool
    x: float
    y: float
    emote: Literal["idle", "wave", "cheer", "dance", "hello", "sit"]


class GroupMessageOut(BaseModel):
    id: int
    group_id: str
    sender_id: str | None
    sender_name: str
    kind: str
    text: str | None = None  # only system messages (server-made) carry text
    envelope: EnvelopeOut | None = None  # the copy for the requesting device; null if there is none for it
    attachment_id: str | None
    filename: str | None = None
    size: int = 0
    duration_ms: int = 0
    created_at: datetime
    deleted: bool = False
    expires_at: datetime | None = None  # v5.1
    scheduled: bool = False  # v5.1 (only the sender ever sees a scheduled one)
    deliver_at: datetime | None = None  # v5.1


class GroupOut(BaseModel):
    id: str
    name: str
    description: str
    kind: str
    parent_id: str | None
    has_avatar: bool
    created_by: str
    created_at: datetime
    member_count: int
    my_role: str | None  # None = not a member (a community group you could join)
    unread: int = 0
    last_message: GroupMessageOut | None = None
    groups: list["GroupOut"] = Field(default_factory=list)  # for a community: its groups
    disappearing_seconds: int = 0  # v5.1
    pinned_message_id: int | None = None  # v5.1


class GroupMessageIn(Strict):
    """v5: no `text`. One envelope per active device of every current member (the sender's included)."""
    kind: Literal["text", "image", "file", "audio", "video"]
    attachment_id: str | None = None
    envelopes: list[EnvelopeIn] = Field(default_factory=list, max_length=500)
    deliver_at: datetime | None = None  # v5.1: send later
    client_id: str | None = _client_id()  # wave 3: as on MessageIn


class MembersIn(Strict):
    members: list[str]


class FlagIn(Strict):
    # 7.3 B: why the viewer's phone closed the photo. "camera" = a camera or a phone was pointed at the screen,
    # "screenshot" = the viewer captured the screen. Either way the photo is destroyed and the SENDER is told; the
    # viewer's account record is not touched (no block, no strike).
    reason: Literal["camera", "screenshot"] = "camera"


# ---- v5.2 push, account deletion, reports ----------------------------------------------------------------------

HEX_TOKEN = r"^[0-9a-fA-F]{64,200}$"
# v8.0: an FCM registration token is NOT an APNs token. It is an instance id, a colon, and a long base64url blob —
# mixed case, up to a few thousand characters. Applying HEX_TOKEN to it (or lower-casing it) breaks Android push
# outright, which is why the two platforms are validated apart. The character set is deliberately a little wider
# than the tokens Google issues today (it also allows "." and "~"), because a 422 on a token that is actually
# valid costs a user every notification they will ever get, while a slightly loose pattern costs nothing: the
# token is only ever sent to Google in a JSON body, never interpolated into a URL, a query or SQL.
FCM_TOKEN = r"^[A-Za-z0-9_.~:-]{20,4096}$"


class PushRegisterIn(Strict):
    """`platform` decides which rules apply. iOS: APNs device token + optional PushKit VoIP token, hex, and the
    server lower-cases them. Android: one FCM registration token, stored exactly as sent, and no VoIP token (FCM
    wakes the app for a call with a high-priority data message on the same token)."""

    platform: Literal["ios", "android"]
    token: str = Field(min_length=1, max_length=4096)
    voip_token: str | None = Field(default=None, max_length=4096)
    sandbox: bool = False  # true for builds run from Xcode (development APNs environment); ignored on Android

    @model_validator(mode="after")
    def _check_tokens(self) -> "PushRegisterIn":
        if self.platform == "ios":
            if not re.match(HEX_TOKEN, self.token):
                raise ValueError("An iOS push token is 64–200 hexadecimal characters.")
            if self.voip_token is not None and not re.match(HEX_TOKEN, self.voip_token):
                raise ValueError("An iOS VoIP token is 64–200 hexadecimal characters.")
        else:
            if not re.match(FCM_TOKEN, self.token):
                raise ValueError("An Android push token is an FCM registration token.")
            if self.voip_token is not None:
                raise ValueError("Android has no separate VoIP token.")
        return self


class PushRegisterOut(BaseModel):
    ok: bool
    push: bool  # APNs is configured on this server (false = registered, but nothing will be sent)


class PushThreadsOut(BaseModel):
    # thread-id (as in a notification's aps.thread-id) → {"chat":"direct","with":user_id} | {"chat":"group","group_id"}
    threads: dict[str, dict]


class DeleteAccountIn(Strict):
    confirm: Literal["DELETE"]


class ReportMessageIn(BaseModel):
    """A message the reporter's device decrypted and chose to disclose. Unknown extra fields are ignored."""

    id: int | str
    kind: str = Field(default="text", max_length=16)
    text: str = Field(default="", max_length=4000)
    sent_at: datetime | None = None


class ReportIn(Strict):
    user_id: str = Field(min_length=1, max_length=32)
    group_id: str | None = Field(default=None, max_length=32)
    reason: Literal["spam", "harassment", "illegal", "other"]
    note: str | None = Field(default=None, max_length=2000)
    messages: list[ReportMessageIn] = Field(default_factory=list, max_length=20)


class ReportOut(BaseModel):
    ok: bool
    id: str


# ---- v6.0 face + ID verification (VERIFY-CONTRACT.md) -----------------------------------------------------------

class VerifyConsentIn(Strict):
    version: str = Field(min_length=1, max_length=16)


class FaceStartOut(BaseModel):
    session_id: str
    challenges: list[str]
    expires_in: int


class PoseOut(BaseModel):
    """6.0.1 live guidance. yaw / pitch: rough degrees from the front baseline (yaw > 0 = the person's left, pitch > 0
    = down); before the baseline exists yaw is absolute and pitch 0."""

    face: bool
    ok: bool
    progress: float
    hint: str | None
    yaw: float
    pitch: float
    next: str | None
    done: bool


class FaceOut(BaseModel):
    status: Literal["passed", "failed", "retry"]
    reason: str | None
    liveness: float
    quality: float


class FaceCheckOut(BaseModel):
    match: bool
    score: float
    reason: str | None


class NameMatchOut(BaseModel):
    result: Literal["match", "partial", "mismatch"]
    score: float
    profile_name: str


class FaceMatchOut(BaseModel):
    result: Literal["match", "mismatch", "no_face"]
    score: float


class IdChecksOut(BaseModel):
    mrz_checksums: bool | None
    aadhaar_signature: bool | None
    expiry: Literal["valid", "expired", "unknown"]


class DobMatchOut(BaseModel):
    result: Literal["match", "mismatch", "unknown"]


class RecoverOut(BaseModel):
    """v7.3 D: what the app needs for its "you already have an account" screen. The number is masked, as the app
    shows it; `created_at` is when that account was made, so the person can recognise it."""

    masked_phone: str  # "+91••••1234"
    created_at: datetime
    token: str  # signed, single-use, 15 minutes, bound to both accounts (app/verify/recover.py)


class IdOut(BaseModel):
    status: Literal["verified", "review", "failed", "retry", "recover"]
    reason: str | None
    doc_type: str
    country: str | None
    name_on_id: str | None
    name_match: NameMatchOut
    face_match: FaceMatchOut
    checks: IdChecksOut
    dob_match: DobMatchOut  # v7.1: the birth date on the ID against the profile's
    # v7.3 D: the identity-recovery offer. Always present, null on every answer but "recover".
    recover: RecoverOut | None = None


class RecoverIn(Strict):
    """v7.3 D: POST /api/verify/recover — delete the old account and verify this one. `confirm` is the word the
    person types on the confirmation screen; anything else is refused (422)."""

    token: str = Field(min_length=20, max_length=4000)
    confirm: Literal["DELETE"]


class VerifyStatusOut(BaseModel):
    consented: bool
    face: Literal["none", "passed", "failed"]
    id: Literal["none", "verified", "review", "failed", "recover"]  # 7.3 D: "recover" = a confirmation is pending
    doc_type: str | None
    name_on_id: str | None
    attempts_left: int
    updated_at: datetime | None
    dob_set: bool = False  # v7.1: the profile has a date of birth (POST /api/verify/id answers 409 without one)
