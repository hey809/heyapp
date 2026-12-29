import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # +919876543210, never shown to others
    # Profile (LinkedIn-style). A profile is "complete" once name and username are set.
    name: Mapped[str] = mapped_column(String(80), default="", index=True)
    username: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True, index=True)
    headline: Mapped[str] = mapped_column(String(120), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    company: Mapped[str] = mapped_column(String(100), default="")
    title: Mapped[str] = mapped_column(String(100), default="")
    location: Mapped[str] = mapped_column(String(100), default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    avatar_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Verification steps done in the app
    face_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    id_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    id_photo_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # only the owner can fetch it
    # v7.1: date of birth. PRIVATE: returned only to the person themselves (MeOut), never in any schema other people
    # see. The ID check compares it with the birth date on the document.
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Public invite alias: share it (or its QR) so people can send you a request. Rotating it kills the old one.
    alias_code: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True, index=True)
    alias_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    alias_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_receipts: Mapped[bool] = mapped_column(Boolean, default=True)
    discoverable: Mapped[bool] = mapped_column(Boolean, default=True)  # False = private account: hidden from search
    # The account identity (PROTOCOL.md §1.2): the phone's Ed25519 sign key, base64url. Replaced when the phone
    # re-registers with a new key; every other device of the user becomes inactive until re-certified.
    identity_pk: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v5.1 emergency wipe (SOS): wipe after `sos_after_seconds` (0 = off) without sending a message.
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sos_after_seconds: Mapped[int] = mapped_column(Integer, default=0)
    sos_warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sos_wiped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v5.1 settings of the "Message yourself" chat (it has no Connection row)
    self_disappearing_seconds: Mapped[int] = mapped_column(Integer, default=0)
    self_pinned_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # v5.2 moderation: set by the operator (python -m app.tools.reports resolve <id> --ban). A suspended account gets
    # 403 on every request, can't sign in, and is hidden from people search.
    banned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ban_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # v6.1 privacy visibility settings (like WhatsApp): "everyone" | "connections" | "nobody"
    profile_photo_visibility: Mapped[str] = mapped_column(String(16), default="everyone")
    last_seen_visibility: Mapped[str] = mapped_column(String(16), default="everyone")
    about_visibility: Mapped[str] = mapped_column(String(16), default="everyone")
    # v8.0 A (VERIFY-CONTRACT.md §8.0 A): the Terms/Privacy checkbox on the sign-in screen. The app sends the version
    # string it showed (`terms_version` on POST /api/auth/verify) and the server writes it down here with the time.
    # `terms_accepted_at` is when THAT version was accepted, so signing in again with the same version does not move
    # it. NULL = never accepted (an account made by a 7.x app, or one that never ticked the box): `MeOut.terms_current`
    # is then false and the app shows the consent screen. The biometric consent for verification is separate and
    # additional (`verify_state.consent_version`); neither implies the other.
    terms_accepted_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def profile_complete(self) -> bool:
        # 7.3 E: the date of birth is compulsory (VERIFY-CONTRACT.md §7.3 E). Identity recovery (§7.3 D) compares it,
        # and the ID check needs it, so an account missing it is not finished: both apps show the profile step while
        # this is false. Accounts made before 7.3 without one land back on that step; everything else they already
        # have (chats, groups, push) is untouched — only connecting and creating groups wait for it.
        return bool(self.name and self.username and self.dob)

    @property
    def verified(self) -> bool:
        return bool(self.id_verified and self.face_verified)


class OtpCode(Base):
    __tablename__ = "otp_codes"

    phone: Mapped[str] = mapped_column(String(20), primary_key=True)
    code: Mapped[str] = mapped_column(String(6))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class ConnRequest(Base):
    """A LinkedIn-style connection request. Accepting it creates a Connection with a private pair alias."""

    __tablename__ = "conn_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    from_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    via: Mapped[str] = mapped_column(String(16), default="search")  # search | alias (code or QR)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | accepted | declined | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Connection(Base):
    """Two people who accepted each other. The pair alias (PAIR-…) exists only while the connection is active."""

    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("user_low", "user_high", name="uq_connection_pair"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_low: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    user_high: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str | None] = mapped_column(String(48), unique=True, nullable=True, index=True)
    via: Mapped[str] = mapped_column(String(16), default="search")  # search | alias
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | ended
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # v5.1: shared chat settings of the pair (either person may change them)
    disappearing_seconds: Mapped[int] = mapped_column(Integer, default=0)
    pinned_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


POLICY_KEYS = (
    "allow_messages", "allow_images", "allow_files", "allow_audio", "allow_video",
    "allow_voice_calls", "allow_video_calls", "require_face",
)


class ConnPolicy(Base):
    """What `owner` lets the other person in the connection do towards them."""

    __tablename__ = "conn_policies"
    __table_args__ = (UniqueConstraint("connection_id", "owner_id", name="uq_policy_owner"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    allow_messages: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_images: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_files: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_audio: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_video: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_voice_calls: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_video_calls: Mapped[bool] = mapped_column(Boolean, default=True)
    require_face: Mapped[bool] = mapped_column(Boolean, default=False)  # they must pass a face check to open my chat


class Block(Base):
    __tablename__ = "blocks"
    __table_args__ = (UniqueConstraint("owner_id", "blocked_id", name="uq_block"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    blocked_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # Indexed since 8.0: deleting an account and the emergency wipe both gather a person's uploads by these two
    # columns, and the table had nothing but its primary key — a full scan of every attachment ever uploaded.
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    size: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(80), default="image/jpeg")
    filename: Mapped[str] = mapped_column(String(200), default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)  # audio / video
    purpose: Mapped[str] = mapped_column(String(16), default="message")  # message | avatar | idproof | group
    group_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Message(Base):
    """A 1:1 message. Since v5 the server never sees its content: `text` stays NULL and the content lives in one
    `Envelope` per device (PROTOCOL.md §2, §5.2)."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Night 3: no single-column index on sender_id — ix_messages_pair (sender_id, recipient_id, id) and
    # ix_messages_sender_client both lead with it (app/db.py _NEW_INDEXES / _REDUNDANT_INDEXES).
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # text | image | viewonce | file | audio | video | call
    text: Mapped[str | None] = mapped_column(Text, nullable=True)  # always NULL since v5 (end-to-end encrypted)
    # Indexed since 8.0: GET /api/attachments/{id} finds the owning message by this column to apply the view-once
    # and scheduled rules, so it runs on EVERY download. Unindexed it was a parallel sequential scan of the whole
    # messages table (measured: 3 125 buffers, ~21 ms at 250 000 messages) per photo, file and voice note.
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachments.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    flag: Mapped[str | None] = mapped_column(String(16), nullable=True)  # 7.3: "camera" | "screenshot" (view-once)
    # v5.1: disappearing timer (stamped at delivery) and scheduled sending (set = not delivered yet, hidden from the
    # recipient; cleared on delivery, when created_at becomes the delivery time)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deliver_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    # wave 3: the sender app's own id for this message (optional); unique per sender (db.py ix_messages_sender_client)
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    caller_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    callee_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # audio | video
    status: Mapped[str] = mapped_column(String(12), default="ringing")  # ringing | connected | ended | missed | declined
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---- linked devices (web app etc.) -----------------------------------------------------

class PrekeyMark(Base):
    """Night 5 (N5-B1-1c): the highest prekey id a phone showed under an identity key it has since replaced.

    Apps remember the highest prekey id per (device, signing key) and drop a device that shows a lower one. The
    device row holds that number for the CURRENT key only, so register K1 with id 9, then K2, then K1 again with
    id 1 was accepted here and silently dropped by every contact's app. Written when a phone's key is replaced;
    at most a handful of rows per phone (routers/keys.py keeps the newest)."""

    __tablename__ = "prekey_marks"

    device_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sign_pk: Mapped[str] = mapped_column(String(64), primary_key=True)
    spk_id: Mapped[int] = mapped_column(Integer, default=0)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Device(Base):
    """A device with its own token and its own end-to-end keys (PROTOCOL.md §1.1, §4).

    kind = "phone" (the primary device; its id is the user's id, so it can certify itself before the row exists)
    or "web" (linked by QR). Key fields are base64url. A device is `active` once it carries a cert from the
    account identity key: the phone certifies itself on registration, a web device is certified by the phone
    (POST /api/keys/certify). Only active devices appear in key bundles and receive envelopes.
    Revoking a device on the phone signs it out and drops it from bundles at once."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80), default="Web")
    kind: Mapped[str] = mapped_column(String(16), default="web")  # phone | web
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # end-to-end keys
    sign_pk: Mapped[str | None] = mapped_column(Text, nullable=True)  # Ed25519 public key
    cert: Mapped[str | None] = mapped_column(Text, nullable=True)  # sign(identity.sk, "HeyDevice/v1" || id || sign_pk)
    spk_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spk_pk: Mapped[str | None] = mapped_column(Text, nullable=True)  # X25519 signed prekey
    spk_sig: Mapped[str | None] = mapped_column(Text, nullable=True)  # sign(sign.sk, "HeySPK/v1" || spk_id_be32 || spk_pk)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    # v5.2 push (app/push.py): APNs device token and PushKit (VoIP) token, lowercase hex, of this device's install.
    # Cleared on sign-out, revoke, account deletion, or when Apple says the token is dead (410 / BadDeviceToken).
    # v8.0: `push_token` also holds an Android FCM registration token, which is mixed-case base64url and can run to
    # thousands of characters — so it is TEXT, not VARCHAR(200), and it is NOT indexed: a PostgreSQL btree entry
    # tops out around 2704 bytes, so indexing it would make registering a long token fail outright. Nothing needs
    # the index: the table has one row per device and every hot path looks a device up by `user_id`. The two
    # places that match on the token itself (registering, clearing a dead token) are rare (app/db.py `_ALTERS`).
    push_platform: Mapped[str | None] = mapped_column(String(16), nullable=True)  # ios | android
    push_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    voip_token: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)  # iOS only, hex
    push_sandbox: Mapped[bool] = mapped_column(Boolean, default=False)
    push_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def has_keys(self) -> bool:
        return bool(self.sign_pk and self.spk_id and self.spk_pk and self.spk_sig)


class LinkRequest(Base):
    """Started by the device that wants to link (shows a QR); approved by scanning it with the phone.
    Since v5 it carries the new device's public keys (PROTOCOL.md §4.2); they travel to the phone via the server."""

    __tablename__ = "link_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    secret: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    device_name: Mapped[str] = mapped_column(String(80), default="Web")
    kind: Mapped[str] = mapped_column(String(16), default="web")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | approved | used | expired
    device_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    token: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sign_pk: Mapped[str | None] = mapped_column(Text, nullable=True)
    spk_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spk_pk: Mapped[str | None] = mapped_column(Text, nullable=True)
    spk_sig: Mapped[str | None] = mapped_column(Text, nullable=True)


class Envelope(Base):
    """One encrypted copy of a message for one device (PROTOCOL.md §2). Exactly one of message_id /
    group_message_id is set. The server stores it and hands it back only to that device; it cannot open it."""

    __tablename__ = "envelopes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Night 3: indexed as (message_id, device_id) and (group_message_id, device_id) — app/db.py _NEW_INDEXES.
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), nullable=True)
    group_message_id: Mapped[int | None] = mapped_column(ForeignKey("group_messages.id", ondelete="CASCADE"), nullable=True)
    device_id: Mapped[str] = mapped_column(String(32), index=True)  # the recipient device
    from_device_id: Mapped[str] = mapped_column(String(32))  # the sending device
    eph: Mapped[str] = mapped_column(Text)  # sender's ephemeral X25519 public key
    spk_id: Mapped[int] = mapped_column(Integer)  # which prekey of the recipient device was used
    nonce: Mapped[str] = mapped_column(Text)
    ciphertext: Mapped[str] = mapped_column(Text)


class Meta(Base):
    """Small key/value table for one-time server migrations (e.g. the v5 switch-over)."""

    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


# ---- groups & communities ---------------------------------------------------------------------

class Group(Base):
    """kind = group | community. A community can hold groups (parent_id) and has an announcement chat of its own."""

    __tablename__ = "groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16), default="group")
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    avatar_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # v5.1
    disappearing_seconds: Mapped[int] = mapped_column(Integer, default=0)
    pinned_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class GroupMember(Base):
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_member"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="member")  # admin | member
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_read_id: Mapped[int] = mapped_column(Integer, default=0)


class GroupMessage(Base):
    __tablename__ = "group_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))  # night 3: ix_group_messages_group_id_id (group_id, id)
    sender_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))  # text | image | file | audio | video | system
    text: Mapped[str | None] = mapped_column(Text, nullable=True)  # only for kind == "system" (server-made, no user content)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachments.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v5.1 (same meaning as on Message)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deliver_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # wave 3, as on Message


# ---- v5.2 moderation -----------------------------------------------------------------------------------------

class Report(Base):
    """A report about a person (App Store guideline 1.2). `messages` holds plaintexts that the reporter's device chose
    to disclose (JSON list of {"id","kind","text","sent_at","server_check"}); the server can't read messages otherwise.
    No foreign keys on purpose: a report about someone outlives their account (for the operator), and a report filed
    by someone who later deletes their account is kept with `reporter_id` set to NULL (anonymised)."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    reporter_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)  # the person reported
    group_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str] = mapped_column(String(16))  # spam | harassment | illegal | other
    note: Mapped[str] = mapped_column(Text, default="")
    messages: Mapped[str] = mapped_column(Text, default="[]")
    # what the reported profile / group looked like when reported (profiles are user content too)
    subject: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | resolved
    resolution: Mapped[str | None] = mapped_column(String(16), nullable=True)  # dismissed | banned
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---- v6.0 face + ID verification (VERIFICATION.md) -----------------------------------------------------------

class VerifyState(Base):
    """One row per person who started verification. What is kept: the consent, the ENCRYPTED face template, and the
    outcome of the ID check — name on the ID, document type, issuing country, expiry, scores, at most the last 4
    characters of the document number (masked), and since 7.1 a keyed FINGERPRINT of the document number (HMAC with
    VERIFY_KEY: recognises the same document on a second account, cannot be turned back into the number) and whether
    the birth date on the ID agreed with the profile. Never: the ID number, the Aadhaar number, the date of birth
    read from the ID, frames or ID photos (except encrypted, for at most 7 days, while a check waits for the
    operator: `review_blob`)."""

    __tablename__ = "verify_state"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    consent_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # face
    face_status: Mapped[str] = mapped_column(String(8), default="none")  # none | passed | failed
    face_template: Mapped[str | None] = mapped_column(Text, nullable=True)  # sealed with VERIFY_KEY (app/verify/store.py)
    face_liveness: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # ID
    # 7.3 D: "recover" = this document is another account's and the same person proved it; the row is the pending
    # verification, written only once the check would otherwise have verified, and it becomes "verified" when they
    # confirm (POST /api/verify/recover) or "failed" when the 15-minute offer runs out (`review_until`).
    id_status: Mapped[str] = mapped_column(String(8), default="none")  # none | verified | review | failed | recover
    id_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)  # day 4: reasons up to ~105 characters (was 80)
    doc_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str | None] = mapped_column(String(3), nullable=True)
    name_on_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    id_number_masked: Mapped[str | None] = mapped_column(String(20), nullable=True)  # e.g. "XXXX XXXX 1234" / "…02C3"
    id_expiry: Mapped[str | None] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD
    id_expiry_state: Mapped[str | None] = mapped_column(String(8), nullable=True)  # valid | expired | unknown
    name_result: Mapped[str | None] = mapped_column(String(8), nullable=True)
    name_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_result: Mapped[str | None] = mapped_column(String(8), nullable=True)
    face_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    mrz_checksums: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    aadhaar_signature: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    id_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(16), nullable=True)  # auto | operator | name_change | dob_change
    # v7.1 identity rules
    doc_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # store.fingerprint(); one ID = one account
    dob_result: Mapped[str | None] = mapped_column(String(8), nullable=True)  # match | mismatch | unknown (the date itself is not kept here)
    dup_face_of: Mapped[str | None] = mapped_column(Text, nullable=True)  # operator note: ids of other accounts with the same face
    # v7.2: why this ended where it did — the per-signal scores and the deciding rule (app/verify/decide.py), as JSON.
    # States, scores and thresholds only: no name, no document number, no date (checked by tests/test_verify_72_decide.py).
    id_why: Mapped[str | None] = mapped_column(Text, nullable=True)
    # ID images waiting for the operator: file name under <DATA_DIR>/verify, sealed; gone after `review_until`.
    # 7.3: on a "recover" row there are no images and `review_until` is when the offer expires (verify.purge).
    review_blob: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AdminAudit(Base):
    """v7.2: every decision made on the operator review site (/admin) — who, when, what, and why (VERIFY-CONTRACT.md
    §7.2 B). One row per sign-in, failed sign-in, sign-out, approve, reject and "delete verification data".
    v7.3: and one per identity recovery — an account deleted by the person who proved they are its holder (§7.3 D).

    No foreign key on purpose: the record of a decision has to outlive the verification data it was about (and the
    account itself), which is the point of an audit trail. It holds no ID data — no name from a document, no document
    number, no image — only the account id, what was done, the operator's reason, and where it was done from."""

    __tablename__ = "admin_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(40), default="operator")  # the password login has no accounts: always
    # "operator" — except 7.3 identity recovery, which is done by the person themselves: "recovery"
    actor_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)  # IPv6 fits in 45
    action: Mapped[str] = mapped_column(String(16), index=True)  # login | login_failed | logout | approve | reject | forget | recover
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)  # who it was about (null for a sign-in)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)  # what the operator typed or chose


class VerifySession(Base):
    """A face challenge handed out by POST /api/verify/face/start: valid 120 s, usable once."""

    __tablename__ = "verify_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    challenges: Mapped[str] = mapped_column(String(80))  # "front,turn_right,turn_left,nod"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 6.0.1 live guidance (POST /api/verify/face/pose): JSON — step index, front baseline, frames accepted, calls
    state: Mapped[str | None] = mapped_column(Text, nullable=True)


class VerifyAttempt(Base):
    """For the daily limits (5 face + 5 ID attempts per person). `counted` = False for a "retry" that was only about
    photo quality; those have their own, higher cap."""

    __tablename__ = "verify_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # face | id | check
    counted: Mapped[bool] = mapped_column(Boolean, default=True)
    outcome: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class RecoveryToken(Base):
    """v7.3 identity recovery (VERIFY-CONTRACT.md §7.3 D): one row per offer to delete an OLD account and verify the
    new one. The token itself is signed and holds everything it is checked against (app/verify/recover.py); this row
    is what makes it SINGLE-USE and lets the offer expire on the server as well as in the token.

    `old_user_id` has no foreign key on purpose: the record of a deletion has to outlive the account it deleted.
    Nothing about the document is kept here — no number, no fingerprint, no name."""

    __tablename__ = "recovery_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)  # the token's `jti`
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)  # the NEW account
    old_user_id: Mapped[str] = mapped_column(String(32), index=True)  # the account that would be deleted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
