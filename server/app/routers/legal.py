"""Public pages both stores link to: /legal/privacy, /legal/terms, /legal/delete-account, /legal/support.
No sign-in, plain HTML, Hey styling, fonts from /fonts/, no external assets.

The operator fills the placeholders through .env: LEGAL_COMPANY, LEGAL_ADDRESS, CONTACT_EMAIL, LEGAL_JURISDICTION
(and BACKUP_DAYS). Anything unset renders as a highlighted TODO marker, and the page carries a banner naming the
.env keys that are still missing, so an unfinished page can't be submitted by accident (§8.0 B).

v8.0 A — VERSIONED CONSENT. /legal/privacy and /legal/terms each declare a date-based version string
(LEGAL_VERSIONS below, printed on the page and served at GET /api/legal/version). The apps show an unticked
"I agree to the Terms and Privacy Policy" checkbox, send the version they showed to POST /api/auth/verify, and show
a re-consent screen when GET /api/me reports `terms_current: false`. So the version must never drift away from the
wording: `page_digest()` hashes the page body (with the operator's own details left unfilled, so .env cannot move
it) and tests/test_store_80.py pins every published version to the exact wording it was published with. Change a
page -> give it a NEW dated version here AND add it to PUBLISHED in that test.

v8.0 B — the pages describe the product as actually built: what the server stores, what it cannot see, the face
template and ID data with their retention, identity recovery (which deletes an account), view-once camera and
screenshot detection (decided on the viewer's own phone), reports and bans, the operator audit trail, push, and the
13+ rule. It is a careful description, not legal advice: have a lawyer read it for the countries you launch in
(VERIFICATION.md §6, "Privacy and law")."""

import hashlib
from html import escape

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session
from ..models import User
from ..schemas import TermsAcceptIn, TermsAcceptOut
from ..security import current_user
from ..services import record_terms_acceptance, terms_current

router = APIRouter(prefix="/legal", include_in_schema=False)
api_router = APIRouter(prefix="/api/legal", tags=["legal"])

# ---- the declared versions (8.0 A) --------------------------------------------------------------------------------
# A date, YYYY-MM-DD. Bump the page's entry whenever its wording changes; every app then shows its re-consent screen
# once. tests/test_store_80.py::test_a_legal_page_cannot_change_without_a_new_version enforces the pairing.
LEGAL_VERSIONS: dict[str, str] = {
    "privacy": "2026-12-20",
    "terms": "2026-12-20",
}

# ---- the numbers the pages print ----------------------------------------------------------------------------------
# Every one of these is enforced somewhere else in the server. They are named here so a sentence can print the real
# number instead of a word like "promptly", and tests/test_legal_pages.py pins each one to the code that enforces it:
# change the code and the test tells you which sentence is now a lie.
MIN_AGE = 13  # routers/auth.py refuses a date of birth younger than this
REVIEW_DAYS = 7  # verify/store.py REVIEW_DAYS: ID images kept for a manual review, deleted by the sweeper
RETENTION_YEARS = 3  # routers/verify.py RETENTION_DAYS: all verification data goes this long after the last sign-in
RECOVER_MINUTES = 15  # verify/recover.py TOKEN_MINUTES: how long an identity-recovery offer can be confirmed
CONSENT_VERSION = "2026-11"  # routers/verify.py CONSENT_VERSION: the biometric consent text version the apps send
TEMPLATE_NUMBERS = 128  # verify/face.py: an SFace face embedding is 128 numbers
DELETE_DAYS = 30  # the deletion promise on /legal/delete-account, for someone who no longer has the app

_CSS = """
@font-face{font-family:Bricolage;src:url(/fonts/bricolage_bold.ttf) format("truetype");font-weight:700;font-display:swap}
@font-face{font-family:Figtree;src:url(/fonts/figtree_regular.ttf) format("truetype");font-weight:400;font-display:swap}
@font-face{font-family:Figtree;src:url(/fonts/figtree_semibold.ttf) format("truetype");font-weight:600 700;font-display:swap}
:root{--ink:#111A2E;--slate:#5A6478;--line:#E6E8EE;--cobalt:#2350D8;--brass-soft:#F7EFDD;--brass:#A47A2A;--on-dark-muted:#B7C0D4}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:var(--ink);font:16px/1.6 Figtree,system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:var(--ink);color:#fff}
.bar{max-width:760px;margin:0 auto;padding:20px 24px;display:flex;align-items:center;gap:20px;flex-wrap:wrap}
.mark{font:700 26px/1 Bricolage,Figtree,system-ui,sans-serif;letter-spacing:-.5px;color:#fff;text-decoration:none}
nav{display:flex;gap:16px;font-weight:600;font-size:15px;flex-wrap:wrap}
nav a{color:var(--on-dark-muted);text-decoration:none}
nav a[aria-current]{color:#fff}
main{max-width:760px;margin:0 auto;padding:32px 24px 64px}
h1{font:700 32px/1.2 Bricolage,Figtree,system-ui,sans-serif;letter-spacing:-.5px;margin:0 0 6px}
h2{font:700 20px/1.3 Bricolage,Figtree,system-ui,sans-serif;margin:34px 0 8px}
.meta{color:var(--slate);margin:0 0 24px;font-size:14px}
a{color:var(--cobalt)}
ul,ol{padding-left:22px}
li{margin:4px 0}
.ph{background:var(--brass-soft);color:var(--brass);padding:0 4px;border-radius:4px;font-weight:600}
.box{border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:20px 0}
.todo{border:2px solid var(--brass);background:var(--brass-soft);color:var(--brass);border-radius:12px;padding:16px 20px;margin:0 0 24px;font-size:15px}
.todo code{font-weight:700}
footer{border-top:1px solid var(--line);color:var(--slate);font-size:14px}
footer div{max-width:760px;margin:0 auto;padding:20px 24px}
@media (max-width:600px){h1{font-size:27px}main{padding:24px 18px 48px}.bar{padding:16px 18px;gap:14px}}
"""


def _ph(value: str, placeholder: str, env_key: str) -> str:
    """Filled -> the value, escaped. Unset -> a highlighted, unmissable TODO marker naming the .env key."""
    if value:
        return escape(value)
    return f'<span class="ph" data-todo="{escape(env_key)}">TODO: [{escape(placeholder)}]</span>'


class _Operator:
    """The operator's own details, as the pages render them. Held in one object so that `page_digest` can render a
    page with every detail deliberately unfilled: filling LEGAL_COMPANY in .env must not change a page's digest,
    but editing a sentence must."""

    def __init__(self, company: str, address: str, email: str, jurisdiction: str, backup_days: int) -> None:
        self._email = email
        self.company = _ph(company, "Company legal name", "LEGAL_COMPANY")
        self.address = _ph(address, "Address", "LEGAL_ADDRESS")
        self.jurisdiction = _ph(jurisdiction, "Jurisdiction", "LEGAL_JURISDICTION")
        self.email = (
            f'<a href="mailto:{escape(email)}">{escape(email)}</a>' if email
            else _ph("", "Contact email", "CONTACT_EMAIL")
        )
        self.backup_days = backup_days

    @property
    def missing(self) -> list[str]:
        """The .env keys still to fill, for the TODO banner."""
        return [
            key for key, filled in (
                ("LEGAL_COMPANY", "TODO" not in self.company),
                ("LEGAL_ADDRESS", "TODO" not in self.address),
                ("CONTACT_EMAIL", bool(self._email)),
                ("LEGAL_JURISDICTION", "TODO" not in self.jurisdiction),
            ) if not filled
        ]

    @property
    def problems(self) -> list[str]:
        """Settings that ARE filled in, but contradict a promise the pages make. An operator who keeps database
        backups for longer than the deletion promise cannot keep that promise: the data is still in a backup when
        the thirty days are up. The page must not be publishable while that is true, so it gets the same banner as
        an unfilled placeholder (tests/test_legal_pages.py)."""
        if self.backup_days > DELETE_DAYS:
            return [
                f"<code>BACKUP_DAYS</code> is <strong>{self.backup_days}</strong>, but these pages promise that a "
                f"deletion request is carried out within <strong>{DELETE_DAYS} days</strong>. Data stays in a "
                f"database backup until that backup is overwritten, so a backup kept longer than "
                f"{DELETE_DAYS} days breaks the promise. Shorten the backup window, or change the promise on both "
                "pages — do not leave it as it is."
            ]
        return []


def _operator() -> _Operator:
    return _Operator(settings.legal_company, settings.legal_address, settings.contact_email,
                     settings.legal_jurisdiction, settings.backup_days)


# Everything unfilled, BACKUP_DAYS pinned: what `page_digest` renders. The digest therefore covers the wording and
# the declared version, and nothing the operator sets in .env.
_DIGEST_OPERATOR = _Operator("", "", "", "", 14)


def _page(title: str, current: str, body: str, op: _Operator) -> HTMLResponse:
    links = "".join(
        f'<a href="/legal/{slug}"{" aria-current=page" if slug == current else ""}>{label}</a>'
        for slug, label in (("privacy", "Privacy"), ("terms", "Terms"),
                            ("delete-account", "Delete account"), ("support", "Support"))
    )
    todo = ""
    if op.missing or op.problems:
        parts = []
        if op.missing:
            keys = ", ".join(f"<code>{k}</code>" for k in op.missing)
            parts.append(
                f"The operator has not filled in {keys} in the server's <code>.env</code>, so the details below are "
                "shown as placeholders."
            )
        parts += op.problems
        notes = "".join(f"<p>{p}</p>" for p in parts)
        todo = (
            '<div class="todo"><strong>TODO — this page is not ready to publish.</strong>'
            f"{notes}<p>Fix this and restart the server before submitting the app to a store.</p></div>"
        )
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Hey</title><meta name="robots" content="index,follow"><style>{_CSS}</style></head>
<body><header><div class="bar"><a class="mark" href="/legal/support">Hey</a><nav>{links}</nav></div></header>
<main>{todo}{body}</main>
<footer><div>Hey is operated by {op.company}, {op.address}. Contact: {op.email}.</div></footer>
</body></html>"""
    # A finished page is static and worth caching. A page still carrying the TODO banner must not: the operator
    # fills .env, restarts, reloads — and has to see it fixed, not a CDN copy from five minutes ago.
    cache = "no-cache" if (op.missing or op.problems) else "public, max-age=300"
    return HTMLResponse(html, headers={"Cache-Control": cache})


# ---- the page bodies ------------------------------------------------------------------------------------------
# One function per page, taking the operator's details, so that the wording can be hashed on its own (page_digest).

def _privacy_body(op: _Operator) -> str:
    return f"""
<h1>Privacy policy</h1>
<p class="meta">Version {LEGAL_VERSIONS["privacy"]} — this is the version the Hey app records when you tick
“I agree to the Terms and Privacy Policy”.</p>

<p>Hey is a private messenger. Your messages, photos, files, voice notes and videos are <strong>end-to-end
encrypted</strong>: they are locked on your device and only the people in the chat can open them. The Hey server stores
them only as sealed envelopes that it cannot read. This policy explains what the server does store, why, for how long,
and what you can do about it.</p>

<div class="box"><strong>In short:</strong> no ads, no tracking, no analytics, no selling or renting of your data, and no
sharing with anyone except the few service providers listed below that are needed to run Hey.</div>

<h2>Who is responsible</h2>
<p>This Hey service is run by {op.company}, {op.address} (“we”, the operator), which is the controller of the personal
data described here. Contact: {op.email}. Hey can be self-hosted: if you use a Hey server run by someone else, that
operator is responsible for it.</p>

<h2 id="cannot-see">What Hey cannot see</h2>
<p>This is the part most policies leave out, so it comes first. It also says where the limits of each promise are.
We would rather you trusted a smaller claim you can check than a bigger one you can't.</p>
<ul>
<li><strong>The contents of your messages.</strong> Text, photos, files, voice notes, videos and the names and
captions you send with them are encrypted on your device for each device of each recipient. The server holds sealed
envelopes and <strong>cannot read</strong> them, cannot search them and cannot hand them to anyone in readable form —
not to an advertiser, not to the operator, not to a court. The one exception is a message a person chooses to
include in a <a href="#reports">report</a>, which their own device sends us in readable form.</li>
<li><strong>What is said or shown in a call.</strong> The audio and video of a call go directly between the two
devices, or through a relay (TURN) server that only forwards encrypted packets. They <strong>never pass through the
Hey server</strong> and are never recorded. Two honest limits. First, the server does know <em>that</em> you and the
other person had a call — see the call log below. Second, to set the call up the two phones have to swap connection
details, and <strong>the server does pass the two phones the connection details</strong> they use to agree their
encryption keys. For a chat you can check that nobody got in the middle, by comparing the code on the chat's Line
page (the pair alias); <strong>a call has no such code you can compare</strong>. So a call is private from everyone except, in theory, a
Hey server that had been changed to attack it. We do not do that. We are telling you it is possible because it is,
and because a chat is the stronger promise of the two.</li>
<li><strong>Who is in a group.</strong> Group messages are end-to-end encrypted to the group's members, but the member
list itself comes from the server and is not yet signed, so a Hey server that had been changed to attack it could add
a hidden recipient to a group. Comparing codes protects one-to-one chats, not group membership.</li>
<li><strong>Your face, from the face template.</strong> If you verify, we keep a <em>template</em> —
{TEMPLATE_NUMBERS} numbers worked out from your face. It is not a photograph, we never keep the camera frames it was
worked out from, and Hey has no feature that turns a template back into a picture. We will not tell you it is
impossible: researchers have shown that <strong>a rough, blurry likeness</strong> can sometimes be rebuilt from
numbers of this kind by someone with the right tools and the template itself. That is exactly why the template is
<strong>encrypted with a key kept out of the database and out of our backups</strong>. What we promise is that we
never rebuild a face from it, and that we keep it locked.</li>
<li><strong>Your document numbers.</strong> We never store your Aadhaar number or any other full document number; see
the keyed fingerprint below.</li>
<li><strong>Your contacts' address book.</strong> Hey never uploads your phone's contacts. You find people by
@username or by an invite code, so the server never learns who is in your address book.</li>
<li><strong>Where you are.</strong> The Hey app can ask your phone for its location for one feature only:
<strong>place locks</strong>, which let you lock a chat so that it opens only near a place you chose. If you use
it, the app asks your permission first. The place you chose is kept on your phone, encrypted, and the check
(“am I near enough?”) is done on your phone. <strong>Your location never leaves your phone</strong>: it is not sent
to the Hey server, and the server has nowhere to put it — there is no location field anywhere in what the apps can
send us. If you never set a place lock, the app never asks for your location at all, and if you say no, everything
else in Hey works as usual. Apart from that, the server sees two things that are close to a location: the
<em>country</em> your connection appears to come from, which is used to pre-fill the dialling code on the sign-in
screen and is not stored, and the “Location” text you may choose to type on your own profile, which other people
can see.</li>
</ul>

<h2>What the server stores</h2>
<ul>
<li><strong>Phone number</strong> — to create your account and sign you in with a one-time code. It is never shown to
other people and can't be searched.</li>
<li><strong>Profile</strong> — the name, <strong>@username</strong>, photo, headline, bio, company, job title,
location and website you choose to add, your invite code (and whether it is switched on), and your settings (read
receipts, appearing in search, who can see your photo, last seen and about, emergency wipe). Your profile can be seen
by other signed-in Hey users, unless you make your account private (then it doesn't appear in search).</li>
<li><strong>Date of birth</strong> — the date you enter on your profile. It is private: it is
<strong>never shown to other people</strong>, not on your profile, not in search, not to your contacts. We use it to
check that you are at least {MIN_AGE} (a younger date is refused) and, if you verify an ID, to compare it with the
date of birth on that ID. You can correct it in the app; changing it after an ID was verified removes the verified badge until
you verify again.</li>
<li><strong>The terms you accepted</strong> — which version of these terms you accepted and when
(version {LEGAL_VERSIONS["terms"]} today). When we publish a new version the app asks you to agree again.</li>
<li><strong>Verification</strong> — only if you choose to verify, and only after you agree: an encrypted face template
and the result of your ID check. See <a href="#verification">Face and ID verification</a> below.</li>
<li><strong>Connections</strong> — connection requests, the people you are connected with, the private code of each
connection, the permissions you set for each person, and the people you block.</li>
<li><strong>Groups and communities</strong> — their names, descriptions and photos, who is a member or admin, and short
notices such as “joined” or “left”. These are not end-to-end encrypted.</li>
<li><strong>Encrypted messages</strong> — one sealed envelope per receiving device and encrypted file uploads. We cannot
read them. To deliver them the server necessarily knows <em>metadata</em>: who sent a message to whom (or to which group),
when, its type (text, photo, file, voice, video), the size of files, the name and duration given with an upload, and
whether it was read, opened, pinned, scheduled or deleted. It can also tell <strong>roughly how long each message
is</strong>: a sealed message is about the size of what is inside it, and this version of Hey does not pad short
messages to hide that.</li>
<li><strong>Calls</strong> — a call log: who called whom, voice or video, when it started, was answered and ended, and how
it ended. The call itself goes directly between the two devices (or through a relay server) and is encrypted; it is
never recorded.</li>
<li><strong>Devices</strong> — for your phone and each linked browser: a name (such as “Chrome on Windows”),
<strong>public encryption keys</strong>, when it was added and last seen, and its push notification tokens.</li>
<li><strong>Push notifications</strong> — the token your phone's operating system gives the app for notifications. A
message notification that our server sends says only “Hey — New message”: it carries <strong>no message text and
no sender</strong>. It does carry a scrambled code for the chat, so your phone can stack one chat's notifications
together, and the number of chats with something unread. Neither can be read back into a name or a number by the
company delivering it. <strong>By default a notification does not say who it is from.</strong> If you choose to, you
can turn on <em>Notification previews</em> in the app's settings; then the Hey app on your phone adds the sender's
name to the notifications it shows. That name is filled in on your phone, from what the app already knows about the
chat — it is not in what our server sends, and Apple and Google never carry it. A notification never shows what a message says. An
incoming-call notification is different: it carries <strong>the caller's display name, the caller's account id and a
call reference</strong>, because your phone's call screen has to show who is calling before you answer.</li>
<li id="reports"><strong>Reports</strong> — when you report someone, the reason, your note, the messages you chose to
include, and what their profile or the group looked like at the time. Because messages are end-to-end encrypted,
reporting is the only way the operator ever sees message text, and only the messages the reporter discloses.</li>
<li><strong>View-once photos closed by a camera or a screenshot</strong> — see
<a href="#viewonce">View-once photos</a> below: for such a message we store that it was closed and which of the two
reasons it was.</li>
<li><strong>Operator decisions</strong> — <strong>every decision the operator makes</strong> about a verification on
the review site is written to an audit trail: when, what was done (signed in, approved, rejected, deleted the
verification data), which account it was about, the reason typed, and the IP address it was done from — the
operator's, or, for an identity recovery, your own, because there it is you who made the decision. It holds nothing
from a document — no name from an ID, no number, no image. It is kept after the account is gone, which is the point
of an audit trail, and we do not delete it on a schedule today. If you ask us what is in it about you, we will tell
you.</li>
<li><strong>Activity</strong> — when you were last online, and when you last sent a message (for the emergency wipe),
and how many verification checks you have tried today (for the daily limit). Whether you are online right now and
your position in a group's Fun Room are kept in memory only, never stored.</li>
<li><strong>Server logs</strong> — the server logs errors and warnings to keep the service running and secure. Set up
the way we recommend, it does <strong>not</strong> keep a line for every request. If an operator turns that request
log on, each line holds an IP address, a time and the address requested on the server — and some of those addresses
contain an account id. Logs never contain message content.</li>
</ul>
<p>When you use “Reveal real destination” on a link, the server visits that link for you and tells you where it leads;
it doesn't keep the link.</p>
<p><strong>Your profile photo and a group's photo are not end-to-end encrypted.</strong> Other people's apps have to
be able to fetch and show them, so the server stores them as ordinary image files and can open them. Everything you
send <em>inside a chat</em> — including photos — is sealed and cannot be opened by the server. If you would rather we
could not see a picture of you at all, don't set a profile photo. You can also set your profile photo to
<strong>“nobody”</strong>, and then the server will not hand it to another person's app at all — not on your profile,
not in a search result, not in a group's member list, and not to anyone who asks for the image directly.</p>

<h2 id="viewonce">View-once photos, cameras and screenshots</h2>
<p>A view-once photo is deleted from the server as soon as it is opened. While it is open, the app watches for the
photo being copied: it looks for a screenshot, and it looks at the viewer's own front camera for another camera or
phone pointed at the screen.</p>
<ul>
<li><strong>That decision is made on that phone.</strong> The camera frames are examined by the app on the device
that is viewing the photo and are thrown away immediately: <strong>no picture of you and nothing from your camera is
sent</strong> to the Hey server or to anyone else — not to us, not to the sender.</li>
<li><strong>What is sent is a flag.</strong> If the app closes the photo, it tells the server
<strong>only that the photo was closed</strong> and which of the two reasons it was (“camera” or “screenshot”). The
sender sees a line in the chat saying the photo was closed for that reason. Nothing is written to the viewer's
account: no mark, no strike, no ban.</li>
<li><strong>It is a courtesy, not a guarantee, and we want to be exact about why.</strong> A photo on a screen can
always be photographed by some other means. And “view once” is something <strong>the Hey apps do</strong> — they
open the photo once and then destroy it — not something the encryption itself can force. The encryption protects the
<em>contents</em> of your photo, which stays unreadable to us either way. It does not stand guard over how the
receiving app chooses to show it. So treat “view once” as a way of saying what you intend, which the app helps with,
and not as a lock. Send view-once photos only to people you trust.</li>
</ul>

<h2 id="verification">Face and ID verification (biometric data)</h2>
<p><strong>Verification is optional.</strong> You can use Hey without it; unverified accounts simply show no verified
badge. Nothing described in this section happens until you tap “I agree” on the consent screen in the app
(consent text version {CONSENT_VERSION}) — <strong>a separate agreement from these terms</strong>, which agreeing to
the terms does not give. Ticking the box on the sign-in screen does not let us take a single camera frame. The
checks run on the Hey server itself, with software we host: your face and your ID are <strong>not</strong> sent to
any other company.</p>
<div class="box"><strong>Your face data in four lines.</strong> We turn a few camera frames into
{TEMPLATE_NUMBERS} numbers and throw the frames away. We keep those numbers, encrypted, to check it is still you
later. We never use them for anything else and never give them to anyone. You can have them deleted at any time, by
deleting your account or by writing to {op.email} — and your account carries on without a badge.</div>
<ul>
<li><strong>What we process.</strong> A few camera frames of your face while you follow on-screen prompts (to check
that a live person is present), and a photo of the front (and, if needed, the back) of an identity document: an
Aadhaar card, a passport, a national ID card or a driving licence.</li>
<li><strong>What we do with it.</strong> From the frames we work out a <em>face template</em> —
{TEMPLATE_NUMBERS} numbers that describe your face. This is <strong>biometric data</strong>, and in several places
the law treats it as a special kind of personal data. We read your document (its machine-readable zone, its QR code,
or its printed text), compare the name on it with the name on your profile, compare the date of birth on it with the
date of birth on your profile, and compare the portrait on it with your face template. So that one document can
verify <strong>only one account</strong>, we work out a <em>keyed fingerprint</em> of the document number: a code
made from the number together with a secret key. It lets us recognise the same document again, and it cannot be
turned back into your number <strong>without that secret key</strong>. We should be straight with you about what that
means: the key is the protection, not the maths. Anyone holding the key could test a guessed number against the
fingerprint. The key lives in the server's settings file, never in the database and never in a database backup. To
notice one person opening several verified accounts, we also compare your face template with the templates of other
accounts; if the same face is found, a person at Hey reviews the check — you are never blocked automatically.</li>
<li><strong>What we keep.</strong> The face template, <strong>encrypted with a key that is kept apart from the
database</strong>; <strong>the name on your ID</strong>; the document type and issuing country; its expiry date;
whether the checks passed and their scores, and which rule decided; the times of the checks; the version of the
consent you gave and when; at most the last four characters of the document number; the keyed fingerprint of the
document number; and whether the date of birth on the ID agreed with your profile.</li>
<li><strong>What we never keep.</strong> The camera frames and the photos of your ID are deleted as soon as the check
has answered — with one exception (next point). We never store your Aadhaar number or any other full document number
— only the keyed fingerprint described above — and the date of birth read from your ID is only compared with the
one on your profile, not stored a second time.</li>
<li><strong>Manual review.</strong> If the automatic check is unsure (for example the name matches only partly), the
photos of your ID are kept <strong>encrypted for at most {REVIEW_DAYS} days</strong> so that the operator can look at
them and decide. They are deleted when the operator decides, and automatically after {REVIEW_DAYS} days at the
latest, whether anyone has looked or not. Every such decision goes into the audit trail described above.</li>
<li id="recovery"><strong>If the document is already on another account.</strong> That usually means it is your own
older account, on a number you no longer use. If your face, your name and your date of birth all match that account,
we offer you its number with <strong>most of the digits hidden</strong> (for example +91••••1234) and the date it was
created, so that you can recognise it. <strong>Nothing happens unless you type DELETE</strong> to confirm: then that
account and everything in it — its chats, messages, groups, connections and files — is <strong>deleted for good</strong>,
and this account becomes the verified one. There is no undo and no way to get it back. The offer
<strong>expires after {RECOVER_MINUTES} minutes</strong> and can be used once. If anything does not match, we only tell you that the
document is already linked to another account, and <strong>nothing about that account</strong>. We keep a record that
an account was deleted this way — when, which account, and the IP address the deletion was confirmed from — in the
operator audit trail described above, which has no end date today.</li>
<li><strong>Aadhaar.</strong> We only use <em>offline</em> verification: the signed QR code printed on your Aadhaar, or
the printed text. We do not contact UIDAI, do not use Aadhaar authentication or e-KYC, and do not store or share your
Aadhaar number. You may use a different document instead.</li>
<li><strong>Why, and on what basis.</strong> Only to show other people that an account belongs to a real person whose
name matches an ID, and to re-check that it is still you (for example when you sign in on a new phone or open a chat
that asks for a face check). The legal basis is your <strong>explicit consent</strong>. We do not use face data for
anything else: no advertising, no profiling, no training of models, no sale or sharing, and no looking up who a
face belongs to — the only comparison between accounts is the duplicate-account check described above.</li>
<li><strong>How long.</strong> Until you delete your account, or until you ask us to delete your verification data
— and in any case no longer than <strong>{RETENTION_YEARS} years after you last used Hey</strong>. That last limit is
not a promise we have to remember to keep: the server checks every half minute and deletes the verification data of
anyone it has not seen for {RETENTION_YEARS} years, on its own.</li>
<li id="withdraw"><strong>Withdrawing consent.</strong> You can withdraw your consent at any time, and you do not
have to give up your account to do it. Two ways:
<ul>
<li><strong>Keep the account.</strong> Write to {op.email} and ask us to delete your verification data. We delete the
face template, the ID check result, the record of your consent and any ID photos still waiting for review.
<strong>Your account stays and simply becomes unverified</strong> — you keep your chats, your groups and your
@username, you only lose the badge. You can verify again later if you want to.</li>
<li><strong>Delete the account</strong> in the app. That deletes the verification data with everything else.</li>
</ul>
Withdrawing is free, needs no reason, and nothing bad happens to your account because you asked. It does not undo
checks that already ran, and it does not remove the operator's audit trail entry for a decision already made.</li>
<li><strong>Automated decision.</strong> The result (verified, under review, not verified) is decided by software. You
can always try again, and you can ask for a person to review the result by writing to {op.email}.</li>
</ul>

<h2>Why we use it</h2>
<p>Only to provide Hey: to sign you in, deliver messages and calls, show profiles and groups, keep accounts secure,
prevent spam and abuse, act on reports, and meet legal obligations. Where the law requires a legal basis, it is the
performance of our contract with you (the terms), our legitimate interest in keeping Hey safe, and compliance with the
law. We don't use your data for advertising, profiling or training, and we don't combine it with other sources.</p>

<h2>Who else receives data</h2>
<ul>
<li><strong>Twilio</strong>, our SMS provider (if the operator has set one up) — your phone number, so that it can
text you a sign-in code. <strong>Twilio makes the code, sends it and holds it</strong>; the Hey server never sees it
and never stores it, and asks Twilio whether the code you typed was right. Twilio is a company in the United States,
so your phone number goes there to be texted.</li>
<li><strong>Apple's push service</strong> — on an iPhone, your push token and the notifications described above go
through Apple (APNs), to wake your phone. Apple sees the token, the words “Hey — New message”, the scrambled chat code
and the unread count — and, for a call, the caller's display name and account id. Apple is a company in the United
States.</li>
<li><strong>Google's push service</strong> — on an Android phone where Hey's notifications are set up, your push token
and the notifications described above go through Google (Firebase Cloud Messaging), to wake your phone. Google sees the
token, the words “New message”, the scrambled chat code and the unread count — and, for a call, the caller's display
name and account id — plus the identifier and app version that Google's own Firebase software on your phone sends to
make delivery work. Google is a company in the United States.</li>
<li><strong>Network and hosting providers</strong> — the companies that host the server or carry its traffic (for
example a cloud provider or Cloudflare). They handle encrypted connections and envelopes on our behalf.
<strong>Cloudflare deserves a plain word.</strong> When Hey runs behind Cloudflare, Cloudflare is where the secure
(HTTPS) connection from your phone ends, before the traffic is passed on to our server. That means Cloudflare can see
what any web server would see: your IP address, which addresses on our server your app talks to and when, and the
information your app sends to sign in — <strong>including your phone number</strong>. It cannot see your messages,
which are still sealed when they pass through. Cloudflare keeps its own technical records under its own privacy
policy and retention rules, which we do not control.</li>
<li><strong>Call connection servers</strong> — to connect a call your device contacts a STUN/TURN server, which sees
your IP address (by default a public STUN service operated by Google). The person you call also learns your IP address,
as with any direct call.</li>
<li><strong>Authorities</strong> — only when the law requires it. We can only ever hand over what the server has; we
cannot decrypt messages.</li>
</ul>
<p>We never sell, rent or trade personal data.</p>

<h2>How long we keep it</h2>
<ul>
<li>Messages stay until they are deleted: by “delete for everyone” (a note that a message was deleted remains), by a
chat's <strong>disappearing messages</strong> timer (5 minutes to 7 days after delivery), when a view-once photo is
opened (its file is deleted), or by the <strong>emergency wipe</strong> (after the number of days you chose without
sending, all your chats are deleted everywhere and you are signed out). Scheduled messages wait, encrypted, until their
time.</li>
<li>Your account and everything else stays until you delete your account.</li>
<li>Verification data: see <a href="#verification">Face and ID verification</a> — camera frames and ID photos are
not kept (ID photos under manual review: encrypted, at most {REVIEW_DAYS} days); the encrypted face template and the
result of the ID check stay until you delete your account or ask us to delete them, and in any case no longer than
{RETENTION_YEARS} years after you last used Hey.</li>
<li><strong>Deleting your account</strong> (in the app, or by writing to us — see
<a href="/legal/delete-account">Delete your account</a>) immediately and permanently removes your account, profile,
photos, your face template and ID check result (and any ID photos awaiting review), connections, requests, blocks,
messages you sent or received, your messages in groups, call log, devices and push tokens. Groups you were in continue
without you. Reports other people filed about you are kept so the operator can handle them; reports you filed are kept
without your identity; and the operator audit trail keeps the record of decisions already made.</li>
<li>Backups of the database are kept for up to {op.backup_days} days, then overwritten. They contain the same
encrypted envelopes, which remain unreadable. <strong>Deleting something does not reach into a backup made
yesterday</strong>: the deleted data is gone from Hey at once, and gone from the backups as the old ones are
overwritten, within {op.backup_days} days. The key that unlocks face templates is not in those backups.</li>
<li>Server logs: the server itself does not delete them on a fixed schedule today. How long they are kept depends on
how the operator runs the server. Ask us and we will tell you what this server keeps.</li>
</ul>

<h2>Your choices and rights</h2>
<ul>
<li>See and edit your profile in the app; make your account private; choose who sees your photo, last seen and about;
turn read receipts off; set disappearing messages and the emergency wipe; remove linked devices; block and report
people.</li>
<li><a href="/legal/delete-account">Delete your account</a> at any time in the app — no need to contact us. This also
deletes your face template and everything else from verification.</li>
<li><strong>Delete only your verification data</strong> and keep the account — see
<a href="#withdraw">Withdrawing consent</a>.</li>
<li>Depending on where you live you may have the right to see the data we hold about you, correct it, delete it, get
a copy of it, object to or restrict what we do with it, and complain to a data-protection authority. Write to
{op.email}. We answer within 30 days. There is no download button for this yet: ask, and a person puts your copy
together by hand.</li>
</ul>

<h2>Security, and what it does not cover</h2>
<p>Messages and the files inside them are end-to-end encrypted. Every connection uses HTTPS. Device keys are made on
your device and never leave it, and you can compare the code on the chat's Line page (the pair alias) with the person
you are talking to. Face templates
and ID photos awaiting review are encrypted with a key kept apart from the database.</p>
<p>Three limits we would rather tell you about than have you discover:</p>
<ul>
<li><strong>Older messages are not protected by new keys.</strong> Each message uses a fresh key on the sending side,
and your phone changes its receiving keys every week. There is no <strong>double ratchet</strong> in this version of
Hey, which is the mechanism Signal uses to retire keys message by message. In plain terms: if someone managed to take
a receiving key off your phone, the messages it could open are the ones from roughly the last
<strong>two weeks</strong>, not all of them, and not any sent after it was replaced.</li>
<li><strong>A linked browser is the weakest device you have.</strong> The browser keeps its keys in its own storage
(IndexedDB). <strong>A browser cannot protect a key as well as a phone can</strong>, where the key sits in hardware
made for it. If this matters to you, don't link a browser, and remove the ones you have in Linked devices.</li>
<li><strong>No system is perfectly secure.</strong> The server is built so that we cannot read your messages, and
that part does not depend on our good behaviour. Everything else here does, and on nobody breaking in.</li>
</ul>

<h2>Younger people</h2>
<p>You must be at least {MIN_AGE} to use Hey. Where your country sets a higher age for using a service like this
without a parent's permission, that higher age applies to you — <strong>some countries set a higher age than
{MIN_AGE}</strong>, and a few set it as high as 18. The app asks for your date of birth while you set up your profile
and refuses a date that makes you younger than {MIN_AGE}. We check the date you give us; we have no way to check it is
true.</p>
<p>We don't knowingly hold data about anyone under {MIN_AGE}. If you believe someone under {MIN_AGE} is using Hey,
write to {op.email} and we will look into it and delete the account.</p>

<h2>Changes</h2>
<p>If this policy changes we give it a new version — the date at the top — and the app asks you to agree again before
you carry on. Your app can always read the current version at <code>/api/legal/version</code>.</p>
"""


def _terms_body(op: _Operator) -> str:
    return f"""
<h1>Terms of use</h1>
<p class="meta">Version {LEGAL_VERSIONS["terms"]} — this is the version the Hey app records when you tick
“I agree to the Terms and Privacy Policy”.</p>

<p>These terms are an agreement between you and {op.company} (“we”), the operator of this Hey service. By ticking the
box on the sign-in screen and creating an account you accept them, together with our
<a href="/legal/privacy">privacy policy</a>. If you downloaded Hey from the App Store, Apple's Standard License
Agreement (EULA) also applies.</p>

<h2>Your account</h2>
<ul>
<li>You must be at least {MIN_AGE}, and allowed to use Hey where you live. Some countries set a higher age for using
a service like this without a parent's permission; if yours does, that age applies to you.</li>
<li>Use your own phone number and real details. One person, one account; don't impersonate anyone.</li>
<li>Keep your phone and codes safe. You are responsible for what happens in your account.</li>
</ul>

<h2>Acceptable use</h2>
<p>Don't use Hey to:</p>
<ul>
<li>harass, bully, threaten, stalk, intimidate or abuse anyone, or encourage violence or self-harm;</li>
<li>share content that is illegal, sexually exploits or endangers children, is sexually explicit without consent,
promotes terrorism or hate against people for who they are, or infringes someone else's rights;</li>
<li>send spam, scams, phishing or malware, or contact people in bulk who didn't ask for it;</li>
<li>break the law, or help anyone else to;</li>
<li>attack, overload, probe or reverse-engineer the service, or get around blocks, permissions, bans or limits;</li>
<li>collect other users' data, or create accounts by automated means.</li>
</ul>

<h2>Zero tolerance for objectionable content and abusive users</h2>
<p>There is no place on Hey for objectionable content or abusive behaviour. Every chat and profile has
<strong>Report</strong> and <strong>Block</strong>: blocking takes effect at once, and a report sends us the reason and
the messages you choose to include (we can't read messages otherwise, because they are <strong>end-to-end
encrypted</strong>). We review reports <strong>within 24 hours</strong> and, when these terms have been broken,
suspend the account responsible, remove it from search, and may report illegal content to the authorities. Suspended
accounts can't sign in. If we suspend your account we will tell you that it has been suspended when you try to sign
in; write to {op.email} to ask why, or if you think we got it wrong.</p>

<h2>Your content</h2>
<p>You own what you send. You give us only the permission needed to store and deliver it — and since messages are
encrypted, all we handle is the sealed envelope. Profile details and group names are visible to other users, so only
post what you are entitled to share.</p>

<h2>Verification, your face and your ID</h2>
<ul>
<li><strong>Verification is optional.</strong> Hey works without it; an unverified account simply shows no badge. It
has its own consent screen in the app, which you must agree to separately — <strong>accepting these terms does not
agree to it</strong>, and agreeing to it does not accept these terms. You can take that agreement back at any time
without giving up your account: see <a href="/legal/privacy#withdraw">Withdrawing consent</a>.</li>
<li>Verify only your own face and your own document. Using someone else's document, or a picture of a picture, is a
breach of these terms and we may suspend the account.</li>
<li>What we process and keep, and for how long, is in the
<a href="/legal/privacy#verification">privacy policy</a>. The result is decided by software; you can ask for a person
to look at it.</li>
<li><strong>Recovering an older account.</strong> If your document is already on another Hey account and your face,
name and date of birth all match it, we offer to move your verification to the account you are using now. If you
confirm, the older account and everything in it — chats, messages, groups, connections and files — is
<strong>deleted for good</strong>. We show you the older account's number with most of the digits hidden and ask you
to type DELETE first. There is no undo. Do not confirm unless you are sure the older account is yours.</li>
</ul>

<h2>View-once photos</h2>
<p>A view-once photo is deleted once it is opened, and the app tries to close it if it detects a screenshot or a
camera pointed at the screen — a check made on the viewer's own phone, which sends us no image. We
<strong>cannot promise that a view-once photo</strong>, or a disappearing message, is never copied: a screen can be
photographed by other means. Send them only to people you trust, and do not treat them as a security guarantee.</p>

<h2>Notifications</h2>
<p>With your permission Hey sends push notifications through your phone's operating system. A message
<strong>notification</strong> never carries the message text, and by default it does not name the sender either; if
you turn on Notification previews in the app, your phone adds the sender's name itself. A call notification carries
the caller's display name, because your phone's call screen has to show who is calling. You can turn notifications
off in your phone's settings at any time.</p>

<h2>The service</h2>
<ul>
<li>Hey is provided “as is”. We work to keep it running and secure but can't promise it will always be available or
error-free. Keep copies of anything important: deleted, disappearing and wiped messages can't be recovered — not even
by us.</li>
<li>To the extent the law allows, we are not liable for indirect or consequential losses, or for what other users send.
Nothing in these terms limits rights you have under consumer law.</li>
<li>You can stop using Hey and <a href="/legal/delete-account">delete your account</a> at any time, in the app or by
writing to us. Deleting is immediate and permanent. We may suspend or close accounts that break these terms.</li>
<li>If we change Hey or these terms materially, <strong>we will give these terms a new version</strong> (the date at
the top) and the app will ask you to agree again before you carry on; smaller changes are published here. Your app
reads the current version from <code>/api/legal/version</code>.</li>
<li>These terms are governed by the laws of {op.jurisdiction}.</li>
</ul>

<h2>Contact</h2>
<p>{op.company}, {op.address} — {op.email}.</p>
"""


def _delete_account_body(op: _Operator) -> str:
    return f"""
<h1>Delete your Hey account</h1>
<p class="meta">This page is for anyone who wants their Hey account and data removed. You do not need to be signed in
to read it.</p>

<div class="box"><strong>In the app:</strong> Settings → <strong>Delete account</strong> → type
<strong>DELETE</strong> (and your app lock PIN, if you set one) → confirm. It happens straight away and cannot be undone.</div>

<h2>In the Hey app (fastest, and no need to contact anyone)</h2>
<ol>
<li>Open Hey and go to <strong>Settings</strong>.</li>
<li>Tap <strong>Delete account</strong>.</li>
<li>Type <strong>DELETE</strong> (and your app lock PIN, if you set one) to confirm.</li>
</ol>
<p>Your account is deleted immediately and permanently. Every device signed in to it is signed out at once.</p>
<p>One detail, because it is the kind of thing a privacy policy should not round off. Your account and every record
about it are removed in a single step, and the files you had uploaded are deleted in the same breath. If the server
cannot remove a particular file at that exact moment — a file being downloaded at the time, for instance — that file
stays on the disk until it can be cleared away, which a tidying job running on the server does within the hour. For
anything you sent in a chat that makes no practical difference:
those files are encrypted, and the only keys were inside your messages, which are now gone, so nobody can open them
again, us included. <strong>A profile photo is the exception</strong>: it was never encrypted, because other people's
apps had to show it, so until it is cleared away it is an ordinary image file on our server.</p>

<h2>What is deleted</h2>
<ul>
<li>Your account and profile: name, @username, photo, headline, bio, company, job title, location, website, date of
birth, invite code and settings.</li>
<li>Your phone number, and any unused sign-in code the server was holding. (When sign-in codes come from Twilio, the
code is Twilio's and expires there on its own.)</li>
<li>Every one-to-one message you sent or received, including scheduled ones, with the encrypted files attached to
them, and every message you sent in a group.</li>
<li>Every file you uploaded or that was sent to you, your profile photo, and any ID photo.</li>
<li>Your connections, the private code of each connection, your per-contact permissions, your connection requests and
your blocks in both directions.</li>
<li>Your call log, your linked devices and their <strong>push notification tokens</strong> (so notifications stop at
once), and your device keys.</li>
<li>Everything from verification, if you ever verified: the encrypted face template, the ID check result, the record
of your consent, and any ID images still waiting for review.</li>
</ul>

<h2>What is not deleted, and why</h2>
<ul>
<li><strong>Groups and communities you were in</strong> continue without you, with the messages other people sent. If
you were the only admin, the longest-standing member becomes admin. A group with no members left is deleted with
everything in it.</li>
<li><strong>Reports other people filed about you</strong> are kept so the operator can deal with them. Reports
<em>you</em> filed are kept without your identity, so that evidence about someone else is not lost.</li>
<li><strong>The operator's audit trail</strong> keeps the record of decisions already made about a verification — when,
what and why. It holds no name from a document, no document number and no image.</li>
<li><strong>Backups</strong> of the database are overwritten within {op.backup_days} days. Your data is gone from Hey
itself straight away. It is gone from the backups as the old ones are overwritten, which takes at most
{op.backup_days} days. Nobody can read a message out of a backup in any case — the envelopes in it are still
sealed.</li>
</ul>

<h2 id="by-email">If you no longer have the app</h2>
<p>If you have lost the phone, deleted the app, or cannot sign in, write to {op.email} from the email address you want
us to reply to, and tell us:</p>
<ul>
<li>the phone number of the Hey account, with its country code;</li>
<li>your @username, if you remember it;</li>
<li>that you are asking us to <strong>delete the account</strong>.</li>
</ul>
<p>We will check that the number is yours before deleting anything. We will ask you to prove it, almost always by
sending a <strong>one-time code</strong> to the number and asking you to quote it back, because the number is the
only thing that proves a Hey account is yours. <strong>We cannot delete an account on the word of an email
alone</strong> — if we did, anyone who learnt your email address could have your account deleted. If you cannot
receive anything on that number any more, tell us, and we will work out together what else you can show us.</p>
<p>Once we are satisfied, we delete the account and the data listed above within <strong>{DELETE_DAYS} days</strong>,
and normally the same day. Database backups made before the deletion are overwritten within {op.backup_days} days,
which is inside that window. You do not need an account to ask, and we do not ask you for a reason.</p>

<h2>Deleting only your verification data</h2>
<p>If you want to keep your account but remove your face template and ID check result, write to {op.email} and ask for
your verification data to be deleted. We delete the face template, the ID check result, the record of your consent and
any ID photos still waiting for review. Your account stays and simply becomes unverified — you keep your chats, your
groups and your @username. You can verify again later. This is also how you withdraw your consent to the face check
without losing anything else.</p>

<h2>Reinstalling later</h2>
<p>Signing up again with the same number creates a <strong>new, empty account</strong>. Nothing from the deleted one
comes back.</p>

<p><a href="/legal/privacy">Privacy policy</a> · <a href="/legal/terms">Terms of use</a> ·
<a href="/legal/support">Support</a></p>
"""


def _support_body(op: _Operator) -> str:
    return f"""
<h1>Hey support</h1>
<p class="meta">We usually answer within one business day.</p>

<div class="box"><strong>Contact us:</strong> {op.email}<br>Please don't send message contents unless you want us to
see them — we can't read your chats, so we can only help with what you tell us.</div>

<h2>Signing in</h2>
<p>Enter your phone number with its country code and type the 6-digit code you receive by SMS. Codes expire after 10
minutes; ask for a new one if it doesn't arrive. You have to tick the box agreeing to the
<a href="/legal/terms">Terms</a> and <a href="/legal/privacy">Privacy policy</a> before Continue works; if we publish
a new version, the app asks you once more.</p>

<h2>Report or block someone</h2>
<p>Open the chat or the person's profile and choose <strong>Report</strong> or <strong>Block</strong>. Blocking ends the
connection at once and hides you from each other. Reports are reviewed within 24 hours.</p>

<h2>Notifications</h2>
<p>Notifications never say what a message says. By default they say only “New message”, not who it is from. To see
the sender's name, turn on <strong>Notification previews</strong> in the app's settings — the name is added on your
phone, not sent by our server. A call notification shows who is calling. If notifications don't arrive, check that
notifications for Hey are allowed in your phone's settings. On Android, notifications reach you when Hey is closed
only if this Hey service has notifications set up; otherwise open Hey to catch up.</p>

<h2>Lost your phone?</h2>
<p>Sign in on a new phone with the same number. Your old messages <strong>cannot be moved to the new phone</strong>.
The server does still hold them, but every one of them is sealed for the keys of the phone you lost, and a new phone
has different keys. Nobody — not you, not us — can open them again. Start the chat afresh. Linked browsers can be
removed from the app's Linked devices screen. The emergency wipe can delete your chats everywhere automatically if
you stop using Hey.</p>

<h2>Delete your account</h2>
<p>In the Hey app, open <strong>Settings → Delete account</strong> and confirm. Your account and data are deleted
immediately and permanently. <a href="/legal/delete-account">Delete your account</a> has the full list and what to do
if you no longer have the app.</p>

<h2>Legal</h2>
<p><a href="/legal/privacy">Privacy policy</a> · <a href="/legal/terms">Terms of use</a> ·
<a href="/legal/delete-account">Delete your account</a></p>
"""


_BODIES = {
    "privacy": _privacy_body,
    "terms": _terms_body,
    "delete-account": _delete_account_body,
    "support": _support_body,
}


def page_digest(page: str) -> str:
    """SHA-256 (first 16 hex characters) of a page's wording, with the operator's own details left unfilled and
    BACKUP_DAYS pinned, so that what the operator puts in .env cannot change it. The declared version string is part
    of the body, so it is covered too. tests/test_store_80.py pins each published version to its digest."""
    return hashlib.sha256(_BODIES[page](_DIGEST_OPERATOR).encode("utf-8")).hexdigest()[:16]


# ---- routes ---------------------------------------------------------------------------------------------------

@api_router.get("/version")
async def legal_version() -> dict[str, str]:
    """8.0 A: the version string each page declares. PUBLIC — the sign-in screen needs it before there is a token.
    `{"terms": "2026-12-16", "privacy": "2026-12-16"}`. The app sends `terms` back as `terms_version` on
    POST /api/auth/verify; GET /api/me then reports `terms_current`."""
    return {"terms": LEGAL_VERSIONS["terms"], "privacy": LEGAL_VERSIONS["privacy"]}


@api_router.post("/accept", response_model=TermsAcceptOut)
async def accept_terms(body: TermsAcceptIn, me: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """8.0 A: record the tick from an app that is ALREADY signed in, so a published new version does not force
    everyone to sign out. POST /api/auth/verify records the tick at sign-in; this is the same record, written while
    the person has a token. Sending a version that is already stored changes nothing (and does not move
    `terms_accepted_at`). A linked browser may call it too: the page is the same page.

    Not in VERIFY-CONTRACT.md §8.0 A, which names only /auth/verify — without it an account that existed before a
    new version had no way to accept it and would be shown the re-consent screen for ever. Additive: an app that
    uses only /auth/verify behaves exactly as the contract says."""
    record_terms_acceptance(me, body.terms_version)
    await session.commit()
    return TermsAcceptOut(ok=True, terms_current=terms_current(me), terms=LEGAL_VERSIONS["terms"])


@router.get("", response_class=RedirectResponse)
async def legal_index():
    return RedirectResponse("/legal/privacy", status_code=307)


@router.get("/privacy", response_class=HTMLResponse)
async def privacy():
    op = _operator()
    return _page("Privacy policy", "privacy", _privacy_body(op), op)


@router.get("/terms", response_class=HTMLResponse)
async def terms():
    op = _operator()
    return _page("Terms of use", "terms", _terms_body(op), op)


@router.get("/delete-account", response_class=HTMLResponse)
async def delete_account_page():
    """8.0 C: Google Play requires a WEB page explaining account deletion for any app with accounts, reachable
    without signing in. This is the URL given in the Play Console."""
    op = _operator()
    return _page("Delete your account", "delete-account", _delete_account_body(op), op)


@router.get("/support", response_class=HTMLResponse)
async def support():
    op = _operator()
    return _page("Support", "support", _support_body(op), op)
