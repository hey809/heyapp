# Hey server: every route, who may call it, on whose data

Generated from the running app: `cd server && python tests/test_sec_n5_a2_routes.py`.
The routes, handlers and the `Needs` column's basis are read from the FastAPI app itself; the rule text and the
wrong-person cases are `RULES` and `CASES` in that file, and its tests fail when the app and this table disagree.

- **a session**: `Authorization: Bearer` token of an account (phone, linked browser, or the 24-hour sign-in token).
  No token, a dead token: 401. A suspended account: 403. Tried on every such route.
- **phone only**: a linked browser's token is answered 403.
- **certified device**: a device the phone has not certified is answered 400 and cannot send.
- **Wrong person**: the status each wrong caller gets in the test matrix (`-` = the route takes no id of someone else's).

135 routes: 22 public, 89 user, 8 phone, 2 sender, 12 operator, 1 metrics, 1 socket.

| Method | Path | Handler | Needs | Who may call it, on whose data | Wrong person gets |
|---|---|---|---|---|---|
| GET | `/admin` | `admin.queue` | operator cookie | The operator session. | - |
| GET | `/admin/audit` | `admin.audit` | operator cookie | The operator session. | - |
| GET | `/admin/case/{user_id}` | `admin.case` | operator cookie | The operator session: any account's verification case. | - |
| POST | `/admin/case/{user_id}/approve` | `admin.approve` | operator cookie | The operator session, with the page's form token. | - |
| POST | `/admin/case/{user_id}/forget` | `admin.forget` | operator cookie | The operator session, with the page's form token. | - |
| POST | `/admin/case/{user_id}/reject` | `admin.reject` | operator cookie | The operator session, with the page's form token. | - |
| GET | `/admin/img/{user_id}/{which}` | `admin.image` | operator cookie | The operator session and a signed, short-lived image token. | - |
| GET | `/admin/login` | `admin.login_page` | operator cookie | The sign-in page itself is open (404 when ADMIN_PASSWORD is unset). | - |
| POST | `/admin/login` | `admin.login` | operator cookie | Whoever has the operator password, with the page's own form token. | - |
| POST | `/admin/logout` | `admin.logout` | operator cookie | The operator session. | - |
| GET | `/admin/queue` | `admin.queue` | operator cookie | The operator session. | - |
| GET | `/admin/{rest:path}` | `admin.unknown` | operator cookie | Nothing: 404. | - |
| GET | `/api/alias` | `auth.get_alias` | a session | Only the caller's own account. | - |
| PATCH | `/api/alias` | `auth.toggle_alias` | a session | Only the caller's own account. | - |
| POST | `/api/alias/rotate` | `auth.rotate_alias` | a session | Only the caller's own account. | - |
| POST | `/api/attachments` | `attachments.upload` | a session | Only for a connection who allows that kind of file, with no block either way. | a stranger: 403; someone the owner blocked: 403 |
| GET | `/api/attachments/{att_id}` | `attachments.download` | a session | The uploader or the person it was sent to. Not before a scheduled message is delivered; a view-once photo only by its recipient, until opened. | a stranger: 404; a plain member / the other side: 404; the owner herself: 403 |
| POST | `/api/auth/logout` | `auth.logout` | a session | Only the caller's own account. Signs out every device. | - |
| POST | `/api/auth/start` | `auth.start` | nothing | Any phone number: asks for a sign-in code. Says whether the number has an account only for the intent the caller named (login / signup). | - |
| POST | `/api/auth/verify` | `auth.verify` | nothing | Whoever holds the code sent to that number: signs in, and creates the account the first time. | - |
| GET | `/api/blocks` | `people.list_blocks` | a session | The caller's own block list. | - |
| GET | `/api/calls` | `calls.history` | a session | The caller's own call history. The other person is shown as the caller may see them now, not as they were when the call was made. | - |
| POST | `/api/calls` | `calls.start_call` | a session | Only to a connection who allows that kind of call, with no block either way. | a stranger: 403; someone the owner blocked: 403 |
| GET | `/api/calls/active` | `calls.active` | a session | The caller's own call in progress. | - |
| GET | `/api/calls/ice` | `calls.ice_servers` | a session | Nobody's data: the server's STUN/TURN list. | - |
| POST | `/api/calls/{call_id}/answer` | `calls.answer` | a session | Only the person being called. | a stranger: 404; the owner herself: 409 |
| POST | `/api/calls/{call_id}/decline` | `calls.decline` | a session | Only the person being called. | a stranger: 404; the owner herself: 409 |
| POST | `/api/calls/{call_id}/end` | `calls.end` | a session | Either party of that call. | a stranger: 404 |
| GET | `/api/contacts` | `messages.list_contacts` | a session | The caller's own connections. | - |
| GET | `/api/contacts/{user_id}/permissions` | `messages.get_permissions` | a session | Either side of that connection. | a stranger: 404; someone the owner blocked: 404 |
| PATCH | `/api/contacts/{user_id}/permissions` | `messages.set_permissions` | a session | Either side of that connection: only what the CALLER allows the other. | a stranger: 404; someone the owner blocked: 404 |
| POST | `/api/contacts/{user_id}/remove` | `messages.remove_contact` | a session | Either side of that connection. | a stranger: 404 |
| GET | `/api/conversations` | `messages.conversations` | a session | The caller's own chats. | - |
| PUT | `/api/conversations/{user_id}/disappearing` | `messages.set_disappearing` | a session | Either side of that chat, while connected and not blocked. | a stranger: 404; someone the owner blocked: 404 |
| GET | `/api/countries` | `geo.countries` | nothing | Nobody's data: the country list. | - |
| GET | `/api/devices` | `devices.list_devices` | a session | The caller's own devices. | - |
| GET | `/api/devices/current` | `devices.current_device_info` | a session | The device this token belongs to. | - |
| POST | `/api/devices/link/approve` | `devices.link_approve` | a session | Only the caller's own account. Phone only (checked in the handler): a linked browser cannot link another. | - |
| POST | `/api/devices/link/start` | `devices.link_start` | nothing | Anyone: starts a link request holding a browser's public keys. Gives no access until a phone approves it. | - |
| POST | `/api/devices/link/status` | `devices.link_status_post` | nothing | Whoever holds the link id: collects the browser's token, once, after the phone approved. | - |
| GET | `/api/devices/link/{link_id}` | `devices.link_status` | nothing | The same poll with the id in the URL (kept for the current web app; first audit M3). | - |
| POST | `/api/devices/logout` | `devices.logout_device` | a session | This linked device only. | - |
| DELETE | `/api/devices/{device_id}` | `devices.revoke_device` | a session | The caller's own linked devices; never the phone. | a stranger: 404 |
| GET | `/api/geo` | `geo.geo` | nothing | Nobody's data: the caller's country from a proxy header. | - |
| GET | `/api/groups` | `groups.my_groups` | a session | The caller's own groups and communities. | - |
| POST | `/api/groups` | `groups.create_group` | a session | Creates a group with the caller's own connections (inside a community: its members). People who may not be added are left out silently. | a stranger: 404; a stranger: 201 |
| GET | `/api/groups/{group_id}` | `groups.get_group` | a session | Members, and members of the group's community. Last message and pin only for members. | a stranger: 404 |
| PATCH | `/api/groups/{group_id}` | `groups.edit_group` | a session | Admins of that group. | a stranger: 404; a plain member / the other side: 403; a community member outside the group: 404 |
| POST | `/api/groups/{group_id}/attachments` | `groups.upload_group_file` | a session | Members of that group. | a stranger: 404; a community member outside the group: 404 |
| GET | `/api/groups/{group_id}/attachments/{att_id}` | `groups.download_group_file` | a session | Members of that group, and only that group's files. | a stranger: 404; a plain member / the other side: 404 |
| GET | `/api/groups/{group_id}/avatar` | `groups.group_avatar` | a session | Members, and members of the group's community. | a stranger: 404 |
| POST | `/api/groups/{group_id}/avatar` | `groups.set_group_avatar` | a session | Admins of that group. | a stranger: 404; a plain member / the other side: 403 |
| POST | `/api/groups/{group_id}/join` | `groups.join_group` | a session | Members of the group's community, unless an admin removed them from it. | a stranger: 404 |
| GET | `/api/groups/{group_id}/keys` | `groups.group_keys` | a session | Members of that group. | a stranger: 404; a community member outside the group: 404 |
| POST | `/api/groups/{group_id}/leave` | `groups.leave_group` | a session | Members of that group: takes the caller out. | a stranger: 404 |
| GET | `/api/groups/{group_id}/members` | `groups.members` | a session | Members, and members of the group's community. Each member's about text, photo flag and last seen as their settings allow, and not to someone on the other side of a block. | a stranger: 404 |
| POST | `/api/groups/{group_id}/members` | `groups.add_members` | a session | Admins of that group, and only their own connections (or the community's members). | a stranger: 404; a plain member / the other side: 403 |
| DELETE | `/api/groups/{group_id}/members/{user_id}/admin` | `groups.dismiss_admin` | a session | Admins of that group; the creator stays an admin. | a stranger: 404; a plain member / the other side: 403 |
| POST | `/api/groups/{group_id}/members/{user_id}/admin` | `groups.make_admin` | a session | Admins of that group. | a stranger: 404; a plain member / the other side: 403 |
| POST | `/api/groups/{group_id}/members/{user_id}/remove` | `groups.remove_member` | a session | Admins of that group; never the creator. | a stranger: 404; a plain member / the other side: 403; a community member outside the group: 404 |
| GET | `/api/groups/{group_id}/messages` | `groups.group_messages` | a session | Members of that group. Someone else's scheduled message is not there yet. | a stranger: 404; a community member outside the group: 404 |
| POST | `/api/groups/{group_id}/messages` | `groups.send_group_message` | a session, certified device | Members of that group; in a community's own chat only its admins. | a stranger: 404; a plain member / the other side: 403; a community member outside the group: 404 |
| DELETE | `/api/groups/{group_id}/messages/{message_id}` | `groups.delete_group_message` | a session | The sender, or an admin of that group. A scheduled message: its sender only. | a stranger: 404; a plain member / the other side: 404; a community member outside the group: 404 |
| DELETE | `/api/groups/{group_id}/messages/{message_id}/pin` | `groups.unpin_group_message` | a session | Members of that group. | a stranger: 404; a community member outside the group: 404 |
| POST | `/api/groups/{group_id}/messages/{message_id}/pin` | `groups.pin_group_message` | a session | Members of that group, on a delivered message of that group. | a stranger: 404; a plain member / the other side: 404; a community member outside the group: 404 |
| POST | `/api/groups/{group_id}/messages/{message_id}/send-now` | `groups.group_send_now` | a session | The sender of that scheduled message. | a stranger: 404; a plain member / the other side: 404 |
| POST | `/api/groups/{group_id}/read` | `groups.mark_group_read` | a session | Members of that group: the caller's own read marker. | a stranger: 404; a community member outside the group: 404 |
| GET | `/api/groups/{group_id}/world` | `groups.group_world` | a session | Members of that group. | a stranger: 404; a community member outside the group: 404 |
| GET | `/api/health` | `main.health` | nothing | Nobody's data: version and which services are set up. | - |
| POST | `/api/keys/certify` | `keys.certify_device` | a session | The caller's own linked devices. Phone only (checked in the handler). | a stranger: 404 |
| POST | `/api/keys/device` | `keys.register_device` | a session | The caller's own keys. The account identity only from the phone (checked in the handler); a browser may only refresh its own prekey. | - |
| POST | `/api/keys/prekey` | `keys.rotate_prekey` | a session | This device's own prekey. | - |
| GET | `/api/keys/{user_id}` | `keys.user_keys` | a session | The caller's own bundle, a connection's, a fellow group member's, or someone with a pending request between them. Anyone else: 403. | a stranger: 403; someone the owner blocked: 403 |
| POST | `/api/legal/accept` | `legal.accept_terms` | a session | Only the caller's own account. | - |
| GET | `/api/legal/version` | `legal.legal_version` | nothing | Nobody's data. | - |
| POST | `/api/links/resolve` | `links.resolve` | a session | Nobody's data: follows a public link. Limited per account. | - |
| GET | `/api/live` | `metrics.live_endpoint` | nothing | Nobody's data. | - |
| DELETE | `/api/me` | `auth.delete_me` | a session | Only the caller's own account. Deletes it (confirm: DELETE). | - |
| GET | `/api/me` | `auth.get_me` | a session | Only the caller's own account. The only place a phone number and date of birth are returned. | - |
| PATCH | `/api/me` | `auth.patch_me` | a session | Only the caller's own account. Profile and privacy settings; badges cannot be set here. | - |
| DELETE | `/api/me/avatar` | `auth.remove_avatar` | a session | Only the caller's own account. | - |
| POST | `/api/me/avatar` | `auth.set_avatar` | a session | Only the caller's own account. | - |
| GET | `/api/me/id-photo` | `auth.get_id_photo` | a session | Only the caller's own account. (Nothing is stored since 6.0.) | - |
| POST | `/api/me/id-photo` | `auth.set_id_photo` | a session | Retired since 6.0: the upload is read and dropped. | - |
| GET | `/api/me/sos` | `sos.get_sos` | a session | Only the caller's own account. | - |
| PUT | `/api/me/sos` | `sos.set_sos` | a session | Only the caller's own account. | - |
| POST | `/api/me/sos/checkin` | `sos.checkin` | a session | Only the caller's own account. | - |
| POST | `/api/me/sos/wipe-now` | `sos.wipe_now` | a session | Only the caller's own account. Wipes the caller's chats (confirm: WIPE). | - |
| POST | `/api/messages` | `messages.send_message` | a session, certified device | Only to a connection who allows that kind of message, with no block either way (or to oneself). | a stranger: 403; someone the owner blocked: 403 |
| POST | `/api/messages/read` | `messages.mark_read` | a session | Only messages sent TO the caller. | a stranger: 200 |
| GET | `/api/messages/scheduled` | `messages.scheduled_messages` | a session | The caller's own scheduled messages. | - |
| DELETE | `/api/messages/{message_id}` | `messages.delete_message` | a session | Only the sender. | a stranger: 404; a plain member / the other side: 404 |
| POST | `/api/messages/{message_id}/flag` | `messages.flag_message` | a session | Only the recipient of that view-once photo. | a stranger: 404; the owner herself: 404 |
| POST | `/api/messages/{message_id}/opened` | `messages.mark_opened` | a session | Only the recipient of that view-once photo. | a stranger: 404; the owner herself: 404 |
| DELETE | `/api/messages/{message_id}/pin` | `messages.unpin_message` | a session | Either side of that chat, on a message they can see, while connected. | a stranger: 404; a plain member / the other side: 404; someone the owner blocked: 404 |
| POST | `/api/messages/{message_id}/pin` | `messages.pin_message` | a session | Either side of that chat, on a delivered message, while connected and not blocked. | a stranger: 404; a plain member / the other side: 404; someone the owner blocked: 404 |
| POST | `/api/messages/{message_id}/send-now` | `messages.send_now` | a session | Only the sender of that scheduled message. | a stranger: 404; a plain member / the other side: 404 |
| GET | `/api/messages/{user_id}` | `messages.list_messages` | a session | Either side of that chat, with no block either way. Someone else's scheduled message is not there yet. | a stranger: 404; someone the owner blocked: 404 |
| GET | `/api/people` | `people.search_people` | a session | The directory: discoverable, complete, not suspended profiles, never either side of a block. About fields, the photo flag and last seen only as each person's settings allow, and a hidden field is not searchable. | - |
| GET | `/api/people/{user_id}` | `people.get_profile` | a session | Anyone's profile by id, each field as their settings allow. 404 if they blocked the caller, are suspended, or have not finished their profile. | someone the owner blocked: 404 |
| DELETE | `/api/push/register` | `notifications.unregister` | a session | This device's own push token. | - |
| POST | `/api/push/register` | `notifications.register` | a session | This device's own push token. | - |
| GET | `/api/push/threads` | `notifications.threads` | a session | The caller's own chats. | - |
| GET | `/api/ready` | `metrics.ready_endpoint` | nothing | Nobody's data: ready or not. | - |
| POST | `/api/reports` | `reports.report` | a session | About anyone, by id; a group only if the reporter is in it. Nothing about the reported person comes back. | a stranger: 404 |
| GET | `/api/requests` | `people.list_requests` | a session | The caller's own pending requests, both directions; never from or to someone on either side of a block. | - |
| POST | `/api/requests` | `people.send_request` | a session | To anyone with a complete profile, by id or invite code. 404 if they blocked the caller. | someone the owner blocked: 404 |
| POST | `/api/requests/{request_id}/accept` | `people.accept_request` | a session | Only the person the request was sent to. | a stranger: 404; the owner herself: 404 |
| POST | `/api/requests/{request_id}/cancel` | `people.cancel_request` | a session | Only the person who sent it. | a stranger: 404; the recipient: 404 |
| POST | `/api/requests/{request_id}/decline` | `people.decline_request` | a session | Only the person the request was sent to. | a stranger: 404 |
| GET | `/api/username/check` | `auth.check_username` | a session | Any username: taken or free. Nothing else about its holder. | - |
| GET | `/api/users/{user_id}/avatar` | `auth.get_avatar` | a session | Anyone's photo, as their photo setting allows (everyone / connections / nobody), and never to someone they blocked. Otherwise 404, the same as no photo. | someone the owner blocked: 404 |
| POST | `/api/users/{user_id}/block` | `people.block_user` | a session | Anyone may block anyone. Changes only the caller's own list and their own connection with that person. | a stranger: 200; a stranger: 404 |
| POST | `/api/users/{user_id}/unblock` | `people.unblock_user` | a session | Removes only the caller's own block. | a stranger: 200 |
| POST | `/api/verify/consent` | `verify.consent` | a session, phone only | Only the caller's own account. | - |
| POST | `/api/verify/face` | `verify.face_enrol` | a session, phone only | Only the caller's own account. The challenge must be the caller's own. | - |
| POST | `/api/verify/face/check` | `verify.face_check` | a session, phone only | Only the caller's own account. The challenge must be the caller's own. | - |
| POST | `/api/verify/face/pose` | `verify.face_pose` | a session, phone only | Only the caller's own account. The challenge must be the caller's own. | - |
| POST | `/api/verify/face/start` | `verify.face_start` | a session, phone only | Only the caller's own account. | - |
| POST | `/api/verify/id` | `verify.id_check` | a session, phone only | Only the caller's own account. | - |
| POST | `/api/verify/recover` | `verify.recover` | a session, phone only | Only the caller's own account. The recovery token must have been made for the caller. | - |
| GET | `/api/verify/status` | `verify.get_status` | a session, phone only | Only the caller's own account. | - |
| WS | `/api/ws` | `ws.websocket` | session token in the handshake | The caller's own event stream; the session token travels in the handshake (A3). | - |
| MOUNT | `/assets` | `static files` | nothing | Nobody's data: the web app's static files. | - |
| GET | `/docs` | `applications.swagger_ui_html` | nothing | Nobody's data (as /openapi.json). | - |
| GET | `/docs/oauth2-redirect` | `applications.swagger_ui_redirect` | nothing | Nobody's data (as /openapi.json). | - |
| GET | `/legal` | `legal.legal_index` | nothing | Nobody's data: redirects to the privacy page. | - |
| GET | `/legal/delete-account` | `legal.delete_account_page` | nothing | Nobody's data. | - |
| GET | `/legal/privacy` | `legal.privacy` | nothing | Nobody's data. | - |
| GET | `/legal/support` | `legal.support` | nothing | Nobody's data. | - |
| GET | `/legal/terms` | `legal.terms` | nothing | Nobody's data. | - |
| GET | `/metrics` | `metrics.metrics_endpoint` | metrics token | The METRICS_TOKEN bearer; 404 for everyone else. | - |
| GET | `/openapi.json` | `applications.openapi` | nothing | Nobody's data: the API description (Caddy answers 404 for it in production; N3-I6). | - |
| GET | `/redoc` | `applications.redoc_html` | nothing | Nobody's data (as /openapi.json). | - |
| GET | `/{path:path}` | `main.web_app` | nothing | Nobody's data: the web app shell. | - |
