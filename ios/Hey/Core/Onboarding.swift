import Foundation

/**
 * Where sign-up goes next, worked out from the account alone: pure, so it is tested without a view or a server
 * (HeyTests/CoreTests `testProfileStepIsShownWhenTheAccountHasNoDateOfBirth`). `AppModel.nextStage` maps
 * `OnboardingStep` onto `Stage`. The other pure half of onboarding, 7.3 F's `AuthIntent`, lives in `Net/Models.swift`
 * with the request it rides on.
 */

/// The sign-up step an account still needs (7.3 E).
enum OnboardingStep: String, Equatable {
    case profile
    case face
    case idPhoto
    case app
}

enum Onboarding {
    /**
     * The next step for `me`. `skippedFace` / `idDone` are this phone's "Verify later" marks.
     *
     * 7.3 E: a missing date of birth means the profile step **on its own**, whatever `profile_complete` says. Before
     * 7.3 the server's `profile_complete` was `name AND username` only, so anyone who already had a profile skipped
     * the profile step, never entered a date of birth, and was then refused at the ID check with 409 "Add your date of
     * birth first" — the owner's bug. The server now counts `dob` too, and this check makes an older server, or a
     * `me` saved by an older build of Hey, harmless.
     */
    static func step(me: Me, skippedFace: Bool, idDone: Bool) -> OnboardingStep {
        if !me.profileComplete || !me.hasDob { return .profile }
        if !me.faceVerified && !skippedFace { return .face }
        if me.faceVerified && !me.idVerified && !idDone { return .idPhoto }
        return .app
    }
}
