# Pre-submission checklist

Work down it in order. Each phase assumes the one before it is done — doing them out of order is how a weekend
disappears. Items marked **STOP** must be true before you press Submit; everything else is recoverable.

The engineering checklists are **not repeated here**. This is the order to do them in and the listing-side items they
do not cover:

- `android/PLAYSTORE.md` → "Release checklist" (build, server, Console, on a real phone, after submission)
- `ios/APPSTORE.md` → §9 "Submission sequence" and §11 "What the owner must do before the first upload"

---

## Phase 0 — Decisions nobody else can make (do these first; some have long lead times)

- [ ] **STOP — Apple Developer Program membership.** Organisation membership needs a **D-U-N-S number**, which can
      take days to weeks if the company does not already have one. Nothing on the App Store side can start without
      it. (`ios/APPSTORE.md` §11.5.) **This is the longest pole in the whole launch — start it today if it is not
      started.**
- [ ] **STOP — a permanent HTTPS address** for the server. Not a `trycloudflare.com` tunnel: the address changes when
      it restarts, and a review server that moves mid-review is a rejection. (`docs/DEPLOY.md`;
      `android/PLAYSTORE.md` blocker 2.)
- [ ] **STOP — the legal entity.** The seller name on the App Store is the legal entity, the copyright line is the
      legal entity, and `LEGAL_COMPANY` on every legal page is the legal entity. Decide it once.
- [ ] Decide the **age rating**: 16+ on Apple is the recommendation, with Play's target audience at 13 and over. Read
      the one trade-off in [`CONTENT-RATING.md`](CONTENT-RATING.md) §"The one thing to decide consciously" and choose
      knowingly.
- [ ] Decide the **launch countries**, then have a lawyer read `/legal/privacy` and the in-app biometric consent text
      for each of them. The face template is special-category data under GDPR Art. 9, is covered by India's DPDP Act,
      and attracts Illinois BIPA's private right of action. `docs/VERIFICATION.md` §6 is the brief to hand them, and
      it flags one specific open question: the consent text (version `2026-11`) was **not** updated when 7.1 added
      cross-account face comparison as a new purpose, and counsel should decide whether that needs a new version and
      re-consent. **Do not list in a country before this is answered for it.**
- [ ] Decide **export compliance** and whether to exclude the **France** storefront until the ANSSI declaration is
      filed. (`ios/APPSTORE.md` §6.)
- [ ] **Untick China mainland** in App Store availability. CallKit is not permitted there and Hey reports every call
      to CallKit. (`ios/APPSTORE.md` §11.6.)

## Phase 1 — The server, before anything is uploaded

- [ ] Server live on the permanent HTTPS address with production settings.
- [ ] **STOP — `DEMO_OTP` is OFF.** With it on, the server hands the sign-in code back to the app, which prints it on
      screen with a "Skip for now" button, **for any phone number**. That is a complete sign-in bypass for anyone who
      can reach the server, and it is on the screenshot the reviewer takes.
- [ ] **STOP — the four legal pages load over https with no TODO banner and no `[placeholder]` left:**
      `/legal/privacy`, `/legal/terms`, `/legal/delete-account`, `/legal/support`. Fill `LEGAL_COMPANY`,
      `LEGAL_ADDRESS`, `CONTACT_EMAIL`, `LEGAL_JURISDICTION`, `LEGAL_UPDATED`, `BACKUP_DAYS` and restart. The pages
      show a loud banner naming any key still missing, on purpose. **Open all four in a browser; do not infer it.**
      (The `/legal/delete-account` route now exists in `server/app/routers/legal.py` — `PLAYSTORE.md` blocker 3 was
      written while it was being added. Existing in the code is not the same as reachable on the host.)
- [ ] `GET /api/legal/version` answers, and the version matches the date printed on the pages. Today that is
      a **date** for both (it was `2026-12-16`, then `2026-12-18`, while this pack was written — the legal pages are
      being edited). Read the current one off `GET /api/legal/version` on the day; never write "8.0 A" in a store
      form. See `DATA-SAFETY.md`, "Correction 2".
- [ ] **Consider fixing the location sentence in `/legal/privacy` now** — [`CONFLICTS.md`](CONFLICTS.md) #1. It costs
      a new dated legal version, which before launch inconveniences nobody and after launch asks every user to
      re-consent. It will never be cheaper than it is today.
- [ ] `REVIEW_PHONE`, `REVIEW_CODE`, `REVIEW_PHONE_2`, `REVIEW_CODE_2` set to **one** pair, used in both stores, with
      numbers that cannot belong to a real person — [`REVIEW-NOTES.md`](REVIEW-NOTES.md) §0 and
      [`CONFLICTS.md`](CONFLICTS.md) #2.
- [ ] Both review accounts signed into once: clean fictional name, username and photo, and **connected to each other**
      so a chat is open the moment a reviewer lands.
- [ ] SMS is configured and a real code arrives on a real number — otherwise sign-in does not work for the public and
      the listing must not imply it does.
- [ ] For iOS only: the APNs `.p8` key is on the server and `GET /api/health` reports `"push": true`. The iOS
      description's line "they ring even when Hey is closed" is **false until this is true**.
- [ ] `VERIFY_KEY` and `ADMIN_PASSWORD` set, and `AADHAAR_CERT_PATH` installed if you launch in India — without the
      certificate a printed Aadhaar card is the weakest document Hey accepts (`docs/VERIFICATION.md` §5a).

## Phase 2 — Build and upload

Follow the existing checklists; the two things most likely to stop you:

- [ ] **STOP (Android) — 16 KB page size reported clean, per library**, in Play Console's app bundle explorer. The
      four native libraries were raised for 8.0 and **nobody has measured the ELF headers** — the Console is the
      proof. `onnxruntime-android` is the one most likely to fail. (`android/PLAYSTORE.md` blocker 1.)
- [ ] **STOP (Android) — `./gradlew connectedAndroidTest` passes on a device.** It is the only test that sees the
      `libsodium.so` the APK actually ships. Run it before anything else after a native-library change.
      (`android/PLAYSTORE.md`, "The crypto safety net".)
- [ ] **STOP (iOS) — `HEY_SERVER_URL` is set** in Codemagic. A TestFlight or App Store build with no built-in address
      opens on a server-address screen a reviewer cannot fill in. `codemagic.yaml` fails the build without it, which
      is the safety net, not the plan. (`ios/APPSTORE.md` §11.1.)
- [ ] (Android) `keystore.properties` exists, the bundle is signed with **your** key, and the upload key is backed up
      somewhere you will still have it in five years. Lose it and this app can never be updated.
- [ ] (iOS) TestFlight internal testing on two real iPhones first, then external — Beta App Review is a free dress
      rehearsal for the real one, with the same notes and demo accounts.

## Phase 3 — Paste the listing (this is the hour this pack exists to save)

Work through [`LISTING-COPY.md`](LISTING-COPY.md) top to bottom; every field has its limit and its count beside it.

**Google Play**

- [ ] Main store listing: app name, short description, full description.
- [ ] **Use the first-release "What's new", not the 8.0 changelog.** Hey has never shipped, so no user has ever had
      7.x. Both texts are in `LISTING-COPY.md`.
- [ ] Category Communication; tags picked from the Console's fixed list.
- [ ] Contact email, website, privacy policy URL.
- [ ] Graphics: 512 × 512 **32-bit PNG with alpha**, artwork filling the square; 1024 × 500 feature graphic with
      **no** alpha; 4–8 phone screenshots composited at **1080 × 1920** with the captions baked in
      ([`SCREENSHOTS.md`](SCREENSHOTS.md)).
- [ ] No tablet screenshots, and **do not opt into tablets, Chromebooks or Play for large screens** — the portrait
      lock on large screens rests on an opt-out that stops working at API 37.
- [ ] App content → Data safety, from [`DATA-SAFETY.md`](DATA-SAFETY.md) Part 1, including the verification
      free-text box.
- [ ] App content → Content rating questionnaire, from [`CONTENT-RATING.md`](CONTENT-RATING.md) Part 1; certificate
      issued.
- [ ] App content → Target audience: 13 and over. **Not** in Designed for Families.
- [ ] App content → App access: the review server and both accounts ([`REVIEW-NOTES.md`](REVIEW-NOTES.md) §1).
- [ ] App content → the declarations `android/PLAYSTORE.md` covers: foreground services "does not use", full-screen
      intent rationale, ads none, advertising ID not used, no government/financial/health/news/COVID.
- [ ] Data deletion URL entered **and opened in a browser**.

**App Store Connect**

- [ ] App Information: name, subtitle, categories, copyright with the real entity.
- [ ] Version: promotional text, description, keywords (**98 bytes — paste it, do not retype it**), What's New.
- [ ] Screenshots: **1320 × 2868 and 1206 × 2622**, no alpha channel. Not the 6.9" set alone —
      [`CONFLICTS.md`](CONFLICTS.md) #4.
- [ ] App Privacy from [`DATA-SAFETY.md`](DATA-SAFETY.md) Part 2 — **including Audio Data = Yes**, which is a change
      from `APPSTORE.md` §4 and needs a matching row in `PrivacyInfo.xcprivacy` from the iOS build owner
      ([`CONFLICTS.md`](CONFLICTS.md) #3).
- [ ] Age rating questionnaire → 16+.
- [ ] URLs: privacy policy, support, account deletion, optional marketing.
- [ ] App Review Information: sign-in required Yes, Account 1 in the fields, the full notes from
      [`REVIEW-NOTES.md`](REVIEW-NOTES.md) §2 in Notes, a contact who will answer during review.
- [ ] Availability: China mainland unticked. Price: Free.
- [ ] Export compliance answered on the build.

## Phase 4 — Before you press Submit

- [ ] **STOP — open every URL in the listing, in a browser, one at a time.** Privacy policy, terms, support, account
      deletion. Any `hey.your-domain.com` left anywhere in a pasted field is a dead link in a published listing.
- [ ] **STOP — read the full description once, out loud, against `LISTING-COPY.md` §4.** If a sentence has crept in
      that is not in that table, it has not been checked against the code. Delete it or check it.
- [ ] **STOP — no forbidden phrase anywhere** in either listing: no "military-grade", no "unhackable", no "nobody can
      ever read it", no forward secrecy, no competitor's name, and nothing about Android notifications arriving while
      the app is closed. The table in `LISTING-COPY.md` §3 is the list.
- [ ] **STOP — the Data safety answers match the build you are uploading.** Specifically: "encrypted in transit =
      Yes" is only true while `android/app/src/main/res/xml/network_security_config.xml` says
      `cleartextTrafficPermitted="false"`. If it was ever flipped to demo against a laptop, check it is back.
- [ ] **STOP — no screenshot shows a real person, a real phone number, a real ID document, or the `DEMO_OTP` "Skip
      for now" button.**
- [ ] Both review accounts signed in once more, today, from a clean install, following your own written instructions
      word for word. If a step in the notes is wrong, the reviewer finds it before you do.
- [ ] (iOS) Xcode Organizer ▸ Generate Privacy Report, read against `DATA-SAFETY.md` Part 2.
- [ ] Release type chosen: **manual release**, or phased over 7 days. Do not let the first launch happen while you
      are asleep.

## After you submit

- [ ] Keep the review server up — through this review and **every update review after it**.
- [ ] Keep the second test device signed in and online if the notes promised it.
- [ ] (Android) Read the pre-launch report. There should be no cleartext-traffic advisory; if one appears, a debug
      resource leaked into the release bundle.
- [ ] Check reports daily. `ios/APPSTORE.md` §8 and the Apple notes both commit to reviewing them within 24 hours,
      and nothing in the code enforces that — a person does. (`python -m app.tools.reports`, or `/admin`.)

---

## The blockers, in one place

Consolidated, not duplicated — each links to the file that owns it. Nothing can be submitted while any **STOP** above
is false; these are the ones that cannot be fixed by typing.

| # | Blocker | Owner | Status |
|---|---|---|---|
| 1 | **16 KB page size**, four native libraries, unmeasured — the Console is the only proof | `android/PLAYSTORE.md` blocker 1 | Open. Needs a device and an upload |
| 2 | **Apple Developer Program membership** (+ D-U-N-S for an organisation), App ID, APNs key | `ios/APPSTORE.md` §11.5 | Open. Longest lead time of anything here |
| 3 | **A permanent HTTPS address**, kept up through every review | `docs/DEPLOY.md`, `android/PLAYSTORE.md` blocker 2 | Open |
| 4 | **The legal pages finished** — `.env` filled, no TODO banner, all four reachable | `android/PLAYSTORE.md` blocker 3, `ios/APPSTORE.md` §11.3 | Route for `/legal/delete-account` now exists in code; reachability unconfirmed |
| 5 | **China mainland excluded** (CallKit) | `ios/APPSTORE.md` §11.6 | A tick box, but easy to forget |
| 6 | **Android 16 target tested on a device** | `android/PLAYSTORE.md` blocker 4 | Open. Needs a device |
| 7 | **Neither app has ever been compiled** | `docs/TEAM-BRIEF.md` | Open. Everything above is downstream of the first successful build |
| 8 | **A lawyer has not read the privacy policy or the biometric consent text** for the launch countries | `docs/VERIFICATION.md` §6 | Open. Blocks the country list, not the upload |
| 9 | **The privacy policy contradicts the app about location** | [`CONFLICTS.md`](CONFLICTS.md) #1 | Open. Cheapest to fix before launch; needs a new dated legal version |
| 10 | **Android has no push client** — the server half is done, the app half is not | [`CONFLICTS.md`](CONFLICTS.md) #5 | Open, and **not a blocker**: the listing tells the truth about it instead |
</content>
</invoke>
