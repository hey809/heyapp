package co.peacehaven.hey

import co.peacehaven.hey.net.MessageOrder
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * 8.1, after SECURITY-AUDIT.md M1 — the order of a conversation (net/MessageOrder.kt).
 *
 * The attack: the server says when each message arrived (`created_at`). If that decides the order, a hostile server
 * can move "yes" and "no" around a question without breaking a single signature. The time sealed inside the message
 * (`sent_at`, and `deliver_at` for a scheduled one) is signed by the sender, so once a message is open its sealed time
 * decides where it goes.
 */
class MessageOrderTest {

    /** One message as the ordering sees it: server id, server time, and what was sealed inside it (null = not open). */
    private data class M(val id: Long, val server: Long, val sentAt: Long? = null, val deliverAt: Long? = null)

    private fun order(vararg ms: M): List<Long> =
        MessageOrder.sorted(ms.toList(), { it.id }) { m -> MessageOrder.key(m.sentAt, m.deliverAt) { m.server } }.map { it.id }

    @Test fun sealedTimeBeatsServerTime() {
        // Question, then "no", then "yes". The server swaps the arrival times of the two answers.
        val question = M(id = 1, server = 1_000, sentAt = 1_000)
        val no = M(id = 2, server = 3_000, sentAt = 2_000)
        val yes = M(id = 3, server = 2_000, sentAt = 3_000)
        assertEquals(listOf(1L, 2L, 3L), order(yes, question, no))
    }

    @Test fun serverCannotMoveAnAnswerAboveTheQuestion() {
        val question = M(id = 5, server = 5_000, sentAt = 5_000)
        val answer = M(id = 6, server = 1, sentAt = 6_000) // the server claims the answer came first
        assertEquals(listOf(5L, 6L), order(answer, question))
    }

    @Test fun anUnopenedMessageFallsBackToServerTime() {
        val a = M(id = 1, server = 1_000, sentAt = 1_000)
        val unopened = M(id = 2, server = 1_500) // not opened yet, or failed to open
        val b = M(id = 3, server = 3_000, sentAt = 2_000)
        assertEquals(listOf(1L, 2L, 3L), order(b, unopened, a))
        assertEquals(1_500L, MessageOrder.key(null, null) { 1_500 })
    }

    @Test fun aSealedTimeOfZeroCountsAsUnopened() {
        // Plain.sentAt defaults to 0 when the field is missing: that is "no sealed time", not "the start of 1970".
        assertEquals(4_000L, MessageOrder.key(0, null) { 4_000 })
    }

    @Test fun aScheduledMessageKeepsItsDeliveryPosition() {
        // Written at 1 000, scheduled for 10 000, delivered at 10 000; a normal message sent at 5 000 in between.
        val scheduled = M(id = 1, server = 10_000, sentAt = 1_000, deliverAt = 10_000)
        val between = M(id = 2, server = 5_000, sentAt = 5_000)
        assertEquals(listOf(2L, 1L), order(scheduled, between))
    }

    @Test fun aScheduledMessageSentNowGoesWhereItWasDelivered() {
        // "Send now" at 3 000: earlier than planned, so the server's time is used — inside the window the sender sealed.
        assertEquals(3_000L, MessageOrder.key(1_000, 10_000) { 3_000 })
    }

    @Test fun theServerCanOnlyPlaceAScheduledMessageInsideTheWindowTheSenderSealed() {
        assertEquals(10_000L, MessageOrder.key(1_000, 10_000) { 999_999 }) // never after the time it was scheduled for
        assertEquals(1_000L, MessageOrder.key(1_000, 10_000) { 5 })        // never before it was written
    }

    @Test fun aDeliveryTimeBeforeTheSentTimeIsIgnored() {
        assertEquals(1_000L, MessageOrder.key(1_000, 500) { 700 })
    }

    @Test fun withoutASealedDeliveryTimeTheServerCannotClaimAMessageWasScheduled() {
        // A late server time alone moves nothing: only the sender can say "deliver this later".
        assertEquals(2_000L, MessageOrder.key(2_000, null) { 900_000 })
    }

    @Test fun tiesAreBrokenByServerIdAndStayStable() {
        val a = M(id = 7, server = 9_000, sentAt = 4_000)
        val b = M(id = 3, server = 1_000, sentAt = 4_000)
        val c = M(id = 5, server = 4_000) // unopened, same key
        assertEquals(listOf(3L, 5L, 7L), order(a, b, c))
        assertEquals(listOf(3L, 5L, 7L), order(c, a, b))
    }

    @Test fun emptyAndSingleLists() {
        assertEquals(emptyList<Long>(), order())
        assertEquals(listOf(1L), order(M(id = 1, server = 1)))
    }
}
