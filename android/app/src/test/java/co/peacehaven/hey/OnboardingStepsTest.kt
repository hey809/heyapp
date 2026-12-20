package co.peacehaven.hey

import co.peacehaven.hey.net.AuthIntent
import co.peacehaven.hey.ui.screens.Onboarding
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * 8.0 — the step counter shown during sign-up (`ui/screens/SignIn.kt`, `object Onboarding`).
 *
 * The point of these tests is the one thing a step counter must never do: lie. Creating an account is always the
 * same five steps, so it gets a number. Logging in is not — `HeyViewModel.nextStage` decides what a returning
 * account still owes from the account itself, so the total is not knowable when the first screen is drawn, and
 * the counter must stay silent rather than guess.
 */
class OnboardingStepsTest {

    // ---- creating an account: every step numbered, in order --------------------------------------

    @Test
    fun `signup numbers the required steps, then the optional ones, in flow order`() {
        val signup = AuthIntent.SIGNUP
        assertEquals("Step 1 of 3", Onboarding.stepLabel(Stage.PHONE, signup))
        assertEquals("Step 2 of 3", Onboarding.stepLabel(Stage.VERIFY, signup))
        assertEquals("Step 3 of 3", Onboarding.stepLabel(Stage.USERNAME, signup))
        assertEquals("Step 1 of 2 · Optional", Onboarding.stepLabel(Stage.FACE, signup))
        assertEquals("Step 2 of 2 · Optional", Onboarding.stepLabel(Stage.ID, signup))
    }

    @Test
    fun `the total in the label is the real number of steps`() {
        assertEquals(5, Onboarding.SIGNUP_STEPS.size)
        // Guards the off-by-one: the last stage must be numbered the same as the total, not one past it.
        assertEquals("Step 2 of 2 · Optional", Onboarding.stepLabel(Stage.ID, AuthIntent.SIGNUP)) // night 2: face + ID are counted as their own optional run
    }

    @Test
    fun `positions are consecutive from zero and cover every signup stage`() {
        val stages = listOf(Stage.PHONE, Stage.VERIFY, Stage.USERNAME, Stage.FACE, Stage.ID)
        assertEquals(stages.indices.toList(), stages.map { Onboarding.position(it) })
        assertEquals(Onboarding.SIGNUP_STEPS.size, stages.size)
    }

    @Test
    fun `steps left counts down to nothing on the last step`() {
        val signup = AuthIntent.SIGNUP
        assertEquals(4, Onboarding.stepsLeft(Stage.PHONE, signup))
        assertEquals(3, Onboarding.stepsLeft(Stage.VERIFY, signup))
        assertEquals(2, Onboarding.stepsLeft(Stage.USERNAME, signup))
        assertEquals(1, Onboarding.stepsLeft(Stage.FACE, signup))
        assertEquals(0, Onboarding.stepsLeft(Stage.ID, signup))
    }

    // ---- logging in: no number, because the total is not known ------------------------------------

    @Test
    fun `login never shows a count`() {
        // A login can end at the code, or carry on into profile, face and ID, depending on the account.
        for (stage in Stage.entries) {
            assertNull("login must not claim a step at $stage", Onboarding.stepLabel(stage, AuthIntent.LOGIN))
            assertNull("login must not claim steps left at $stage", Onboarding.stepsLeft(stage, AuthIntent.LOGIN))
        }
    }

    @Test
    fun `an unknown intent shows no count`() {
        // vm.authIntent is null when an older session left the stage behind: show nothing rather than assume signup.
        for (stage in Stage.entries) {
            assertNull(Onboarding.stepLabel(stage, null))
            assertNull(Onboarding.stepsLeft(stage, null))
        }
    }

    // ---- stages that are not steps ----------------------------------------------------------------

    @Test
    fun `welcome and the app itself are not numbered steps`() {
        // WELCOME is a choice (log in or create account), not a step; APP is past the end of onboarding.
        assertNull(Onboarding.position(Stage.WELCOME))
        assertNull(Onboarding.position(Stage.APP))
        assertNull(Onboarding.stepLabel(Stage.WELCOME, AuthIntent.SIGNUP))
        assertNull(Onboarding.stepLabel(Stage.APP, AuthIntent.SIGNUP))
        assertNull(Onboarding.stepsLeft(Stage.APP, AuthIntent.SIGNUP))
    }

    @Test
    fun `every stage either has a position or is deliberately excluded`() {
        // If someone adds a Stage, this test and the `when` in Onboarding.position both have to be looked at.
        val numbered = Stage.entries.filter { Onboarding.position(it) != null }
        val excluded = Stage.entries.filter { Onboarding.position(it) == null }
        assertEquals(listOf(Stage.PHONE, Stage.VERIFY, Stage.USERNAME, Stage.FACE, Stage.ID), numbered)
        assertEquals(listOf(Stage.WELCOME, Stage.APP), excluded)
    }
}
