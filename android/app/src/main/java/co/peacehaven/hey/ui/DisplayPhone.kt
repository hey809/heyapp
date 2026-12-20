package co.peacehaven.hey.ui

/**
 * Wave 3 (CI walk 40-my-profile: "+919000000001"): my number with its country code set apart — "+91 90000 00001".
 * The same rule as iPhone (`displayPhone`, ios/Hey/UI/Screens/People/ProfileScreens.swift):
 *  - the code is the longest of the country list's dial codes (1–3 digits) that starts the number and leaves digits
 *    after it; ITU country codes never start one another, so at most one fits;
 *  - an Indian number with 10 digits after +91 is grouped 5 + 5, as on the code step; any other number keeps its
 *    digits together after the code ("+1 2025550123");
 *  - no list yet, no match, or not "+digits": shown exactly as it is.
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/DisplayPhoneTest.kt).
 */
fun displayPhone(phone: String, dialCodes: List<String>): String {
    if (!phone.startsWith("+")) return phone
    val digits = phone.drop(1)
    if (digits.isEmpty() || !digits.all { it in '0'..'9' }) return phone
    val codes = dialCodes.map { c -> c.filter { it in '0'..'9' } }.filter { it.length in 1..3 }.toSet()
    val code = (3 downTo 1).map { digits.take(it) }.firstOrNull { it in codes && it.length < digits.length } ?: return phone
    val rest = digits.drop(code.length)
    if (code == "91" && rest.length == 10) return "+91 ${rest.take(5)} ${rest.drop(5)}"
    return "+$code $rest"
}
