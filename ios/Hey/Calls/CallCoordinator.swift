import CallKit
import Combine
import SwiftUI
import UIKit
import WebRTC

/**
 * Glue between AppModel's call signalling (`activeCall`, `startCall` / `answerCall` / `declineCall` / `endCall`, the
 * hooks), WebRTC (`CallEngine`), CallKit (`CallKitBridge`) and PushKit (`PushCenter`). Attached once at launch from
 * `HeyApp.init` (so a call that woke the app from a VoIP push can connect before any screen exists).
 *
 * Multi-device rules (same as web engine.js / Android):
 * - media starts only for the call THIS phone started or answered; signals for anything else are dropped;
 * - the caller sends the offer only after "answered" (`onCallAnswered`);
 * - the callee opens and CONNECTS the WebSocket before `POST /answer` (offers to an unconnected callee are lost);
 * - "Answered on another device" / declined elsewhere end the ringing CallKit call with the matching reason.
 */
@MainActor
final class CallCoordinator: ObservableObject {
    static let shared = CallCoordinator()

    /// Mirror of `model.activeCall`.
    @Published private(set) var call: Call?
    /// The media of the call this phone started or answered.
    @Published private(set) var engine: CallEngine?
    /// The call screen is minimised to the pill.
    @Published var minimized = false
    /**
     * Night 3 (IU4): the microphone is not allowed for this call. The call screen stays up and says so, with
     * "Open Settings" (`openMicrophoneSettings`) and End — it used to hang up at once with a toast hidden behind the
     * call screen, so the call just vanished. No media starts meanwhile (nothing is sent, the other side hears
     * nothing), and the call ends by itself after `micGiveUpSeconds` if nobody chooses.
     */
    @Published private(set) var micDenied = false
    static let micGiveUpSeconds: UInt64 = 45

    private(set) weak var model: AppModel?
    private var bag = Set<AnyCancellable>()
    private var answeredHere = Set<String>()
    private var lostHere = Set<String>()
    private var pendingAnswer: String?
    /// Calls reported to CallKit from a VoIP push that AppModel doesn't know yet.
    private var pushed: [String: Date] = [:]

    /// A call is ringing or running on this phone (voice notes and video playback stay out of its audio session).
    var inCall: Bool { call != nil || engine != nil }

    private init() {}

    /// Called once from `HeyApp.init`.
    func attach(_ model: AppModel) {
        guard self.model == nil else { return }
        self.model = model
        model.onCallSignal = { [weak self] callId, signal, data in self?.signal(callId, signal, data) }
        model.onCallAnswered = { [weak self] c in self?.remoteAnswered(c) }
        model.onCallEnded = { [weak self] in self?.engineDown() }

        let ck = CallKitBridge.shared
        ck.onAnswer = { id in Task { @MainActor in CallCoordinator.shared.answer(id) } }
        ck.onEnd = { id in Task { @MainActor in CallCoordinator.shared.endFromSystem(id) } }
        ck.onMute = { id, muted in
            Task { @MainActor in
                if let e = CallCoordinator.shared.engine, e.callId == id { e.setMuted(muted) }
            }
        }
        ck.onReset = { Task { @MainActor in CallCoordinator.shared.resetAll() } }

        model.$activeCall
            .receive(on: RunLoop.main)
            .sink { [weak self] c in self?.sync(c) }
            .store(in: &bag)
        PushCenter.shared.attach(model)
    }

    // MARK: - state

    private func sync(_ c: Call?) {
        let old = call
        call = c
        if let old, old.id != c?.id { gone(old) }
        if let c, old?.id != c.id { began(c) }
    }

    private func began(_ c: Call) {
        guard let model else { return }
        minimized = false
        pushed[c.id] = nil
        model.liveSocket.start() // stays open in the background while a call runs
        if c.incoming {
            if c.status == "ringing" && !CallKitBridge.shared.isReported(c.id) {
                CallKitBridge.shared.reportIncoming(callId: c.id, name: displayName(c), video: c.isVideo)
            }
            if pendingAnswer == c.id { answer(c.id) }
        } else {
            CallKitBridge.shared.startOutgoing(callId: c.id, name: displayName(c), video: c.isVideo) {
                // CallKit refused (e.g. another call is active): run the audio session ourselves.
                CallKitBridge.configureAudio(video: c.isVideo)
                let rtc = RTCAudioSession.sharedInstance()
                rtc.lockForConfiguration()
                try? rtc.setActive(true)
                rtc.unlockForConfiguration()
                rtc.isAudioEnabled = true
            }
            startEngine(c, role: .caller)
        }
    }

    private func gone(_ old: Call) {
        engineDown()
        micDenied = false
        let id = old.id
        minimized = false
        if pendingAnswer == id { pendingAnswer = nil }
        let reason: CXCallEndedReason
        if lostHere.contains(id) {
            reason = .failed
        } else if old.incoming && !answeredHere.contains(id) {
            // AppModel words these toasts when it ends a ringing call (see AppModel.onCallEvent).
            switch model?.toast {
            case "Answered on another device"?: reason = .answeredElsewhere
            case "Call declined"?: reason = .declinedElsewhere
            default: reason = .unanswered
            }
        } else {
            reason = .remoteEnded
        }
        CallKitBridge.shared.reportEnded(callId: id, reason: reason) // no-op when this phone ended it through CallKit
        answeredHere.remove(id)
        lostHere.remove(id)
        // The server's rule: no open socket in the background (pushes go to devices without one).
        closeSocketIfIdleInBackground()
    }

    /**
     * Night 2: the socket a call opened in the background closes once no call is ringing, running or about to be
     * answered — also for a VoIP-pushed call that never became this phone's call (cancelled, answered elsewhere) or one
     * ended by a push, which used to leave it open: the server then counted this phone as online and sent it no
     * pushes for new messages.
     */
    private func closeSocketIfIdleInBackground() {
        guard let model, UIApplication.shared.applicationState == .background else { return }
        if !LiveRule.keepOpenInBackground(callActive: model.activeCall != nil, callPending: !pushed.isEmpty || pendingAnswer != nil) {
            model.liveSocket.stop()
        }
    }

    private func engineDown() {
        engine?.end()
        engine = nil
    }

    private func resetAll() {
        engineDown()
        if model?.activeCall != nil { model?.endCall() }
    }

    /// Name for CallKit and the call screen.
    func displayName(_ c: Call) -> String {
        c.person?.name ?? model?.contact(c.otherId)?.name ?? "Hey call"
    }

    // MARK: - media

    private func startEngine(_ c: Call, role: CallEngine.Role) {
        guard let model, engine?.callId != c.id else { return }
        engine?.end()
        let id = c.id
        let e = CallEngine(callId: id, role: role, video: c.isVideo,
                           sendSignal: { [weak model] signal, data in model?.sendSignal(callId: id, signal: signal, data: data) },
                           onLost: { [weak self] in self?.connectionLost(id) })
        engine = e
        Task {
            guard await model.microphoneAllowed() else {
                guard engine === e, call?.id == id else { return }
                engineDown() // no media without the microphone
                micDenied = true
                Task { [weak self] in
                    try? await Task.sleep(nanoseconds: CallCoordinator.micGiveUpSeconds * 1_000_000_000)
                    guard let self, self.micDenied, self.call?.id == id else { return }
                    self.micDenied = false
                    model.showToast("Allow the microphone for Hey in Settings to make calls.")
                    self.hangUp()
                }
                return
            }
            if c.isVideo, !(await model.cameraAllowed()) {
                e.toggleCamera() // camera off; the call goes on with sound
                model.showToast("Allow the camera for Hey in Settings to show your picture.")
            }
            let ice = (try? await model.api.iceServers()) ?? model.iceServers
            guard engine === e else { return }
            e.prepare(ice: ice)
        }
    }

    private func signal(_ callId: String, _ signal: String, _ data: JSONValue?) {
        // Only the call this phone started or answered (a ringing-only phone ignores them).
        guard let e = engine, e.callId == callId else { return }
        e.onSignal(signal, data)
    }

    private func remoteAnswered(_ c: Call) {
        guard let e = engine, e.callId == c.id, e.role == .caller else { return }
        e.makeOffer()
    }

    private func connectionLost(_ id: String) {
        guard call?.id == id else { return }
        lostHere.insert(id)
        model?.showToast("Call ended. The connection was lost.")
        hangUp()
    }

    // MARK: - actions (call screen, CallKit, push)

    /// Accept the ringing call (through CallKit so the system UI stays in step).
    func accept() {
        guard let c = call, c.incoming else { return }
        let id = c.id
        CallKitBridge.shared.requestAnswer(callId: id) { [weak self] in self?.answer(id) }
    }

    /// Hang up / decline / cancel.
    func hangUp() {
        guard let id = call?.id ?? model?.activeCall?.id else { return }
        CallKitBridge.shared.requestEnd(callId: id) { [weak self] in self?.endFromSystem(id) }
    }

    /// Night 3 (IU4): "Open Settings" on the call screen when the microphone is denied. The call is ended first: iOS
    /// restarts Hey when a privacy permission changes, so it could not go on, and the other side must not be left on
    /// a silent line.
    func openMicrophoneSettings() {
        micDenied = false
        hangUp()
        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
    }

    func toggleMute() {
        guard let e = engine else { return }
        e.setMuted(!e.muted)
        CallKitBridge.shared.requestMute(callId: e.callId, muted: e.muted)
    }

    /// CallKit answered `id`: media first, then the socket must be CONNECTED, then `POST /answer`.
    func answer(_ id: String) {
        guard let model else { pendingAnswer = id; return }
        guard let c = model.activeCall, c.id == id else {
            // Answered from a VoIP push before AppModel knows the call: it arrives via refreshAll / the socket.
            pendingAnswer = id
            model.liveSocket.start()
            model.refreshAll()
            return
        }
        guard c.incoming, !answeredHere.contains(id) else { return }
        answeredHere.insert(id)
        pendingAnswer = nil
        minimized = false
        startEngine(c, role: .callee)
        Task {
            model.liveSocket.start()
            var waited = 0
            while !model.isLive && waited < 100 { // up to 10 s
                try? await Task.sleep(nanoseconds: 100_000_000)
                waited += 1
            }
            guard model.activeCall?.id == id else { return }
            // Night 3 (IU4): not answered without the microphone — the caller would sit on a silent line.
            guard !self.micDenied else { return }
            model.answerCall()
        }
    }

    /// The person ended / declined the call from CallKit (system UI or our buttons through CallKit).
    private func endFromSystem(_ id: String) {
        if pendingAnswer == id { pendingAnswer = nil }
        guard let model else { return }
        if let c = model.activeCall, c.id == id {
            if c.incoming && c.status == "ringing" && !answeredHere.contains(id) { model.declineCall() } else { model.endCall() }
        } else if pushed.removeValue(forKey: id) != nil {
            let api = model.api
            Task { _ = try? await api.declineCall(id: id) }
        }
    }

    /// A VoIP push already reported `id` to CallKit: connect and load the call; take it off the screen if it's gone.
    func pushedCall(_ id: String) {
        guard let model else { return }
        if model.activeCall?.id == id { return }
        guard model.stage == .app, model.api.token != nil else {
            CallKitBridge.shared.reportEnded(callId: id, reason: .failed)
            return
        }
        pushed[id] = Date()
        model.liveSocket.start()
        model.refreshAll() // loads GET /api/calls/active into activeCall
        Task {
            let active = try? await model.api.activeCall()
            guard pushed[id] != nil, model.activeCall?.id != id else { return }
            if active?.id != id || active?.active != true {
                pushed[id] = nil
                CallKitBridge.shared.reportEnded(callId: id, reason: .unanswered)
                closeSocketIfIdleInBackground() // Night 2
            }
        }
    }

    /// A VoIP push said `id` is over (CallKit was already told by PushCenter).
    func pushedEnded(_ id: String) {
        pushed[id] = nil
        if pendingAnswer == id { pendingAnswer = nil }
        // Without a socket AppModel can't hear about it: clear the ringing call locally (the server already ended it).
        if let c = model?.activeCall, c.id == id, !answeredHere.contains(id) { model?.endCall() }
        closeSocketIfIdleInBackground() // Night 2
    }
}
