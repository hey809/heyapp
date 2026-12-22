package co.peacehaven.hey.net

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/**
 * Day 4 (D3): the server's `avatar_changed` socket event (server/app/routers/auth.py, POST / DELETE /me/avatar):
 * `{"type": "avatar_changed", "user_id": "...", "has_avatar": true|false}`. It goes to that person's connections and
 * (day 4) to everyone who shares a group with them. Only connections also get `contacts_changed`, so for a group
 * co-member this is the only sign that a photo changed. iOS handles the same event (AppModel.swift, forgetAvatar).
 *
 * Pure, so it is unit tested (AvatarEventTest); HeyViewModel.handle drops the cached photo and bumps avatarVersion.
 */
object AvatarEvent {
    /** [hasAvatar] is null when the event didn't say (then only the cached copy is dropped). */
    data class Change(val userId: String, val hasAvatar: Boolean?)

    /** The change in [e], or null when it names nobody (a malformed event changes nothing). */
    fun parse(e: JsonObject): Change? {
        val uid = (e["user_id"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()
        if (uid.isNullOrEmpty()) return null
        val has = (e["has_avatar"] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull
        return Change(uid, has)
    }

    /**
     * Group member lists are cached on the phone; their `has_avatar` decides photo or initials. The member who changed
     * gets the new flag; the list is returned as it was (same instance) when nothing in it changes.
     */
    fun applyToMembers(members: List<GroupMember>, c: Change): List<GroupMember> {
        val has = c.hasAvatar ?: return members
        if (members.none { it.id == c.userId && it.hasAvatar != has }) return members
        return members.map { if (it.id == c.userId) it.copy(hasAvatar = has) else it }
    }
}
