package co.peacehaven.hey

import co.peacehaven.hey.net.AvatarEvent
import co.peacehaven.hey.net.GroupMember
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Test

/** Day 4 (D3): the `avatar_changed` socket event (net/AvatarEvent.kt), in the shape server/app/routers/auth.py sends. */
class AvatarEventTest {
    private fun ev(s: String): JsonObject = Json.parseToJsonElement(s).jsonObject

    @Test fun `the server's event is read`() {
        assertEquals(AvatarEvent.Change("u1", true), AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":"u1","has_avatar":true}""")))
        assertEquals(AvatarEvent.Change("u1", false), AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":"u1","has_avatar":false}""")))
    }

    @Test fun `without has_avatar only the cache is dropped`() {
        assertEquals(AvatarEvent.Change("u1", null), AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":"u1"}""")))
        assertEquals(AvatarEvent.Change("u1", null), AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":"u1","has_avatar":"yes"}""")))
    }

    @Test fun `an event naming nobody changes nothing`() {
        assertNull(AvatarEvent.parse(ev("""{"type":"avatar_changed"}""")))
        assertNull(AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":""}""")))
        assertNull(AvatarEvent.parse(ev("""{"type":"avatar_changed","user_id":42}""")))
    }

    @Test fun `the cached group member list follows the change`() {
        val list = listOf(GroupMember("u1", "Meera"), GroupMember("u2", "Kiran", hasAvatar = true))
        val added = AvatarEvent.applyToMembers(list, AvatarEvent.Change("u1", true))
        assertEquals(listOf(true, true), added.map { it.hasAvatar })
        val removed = AvatarEvent.applyToMembers(list, AvatarEvent.Change("u2", false))
        assertEquals(listOf(false, false), removed.map { it.hasAvatar })
        // nothing to change: the same list back (no needless recomposition)
        assertSame(list, AvatarEvent.applyToMembers(list, AvatarEvent.Change("u2", true)))
        assertSame(list, AvatarEvent.applyToMembers(list, AvatarEvent.Change("u9", true)))
        assertSame(list, AvatarEvent.applyToMembers(list, AvatarEvent.Change("u1", null)))
    }
}
