import AVFoundation
import CallKit
import UIKit
import WebRTC

/**
 * CallKit for Hey calls: the system incoming-call screen (also on the lock screen), outgoing calls in the status bar,
 * audio session activation, and mute / end from the system UI. Not main-actor isolated on purpose: PushKit must report
 * an incoming call synchronously from its delegate. The provider's delegate runs on the main queue; the `on…` hooks
 * are set by `CallCoordinator`.
 *
 * Privacy: calls are not added to the Phone app's Recents (`includesCallsInRecents = false`); the caller is shown as
 * "Hey call" unless Settings → Privacy → Notifications is "Sender" (5.1 §3).
 *
 * App Store: CallKit may not be used in apps on the China mainland storefront — exclude that storefront (APPSTORE.md).
 */
final class CallKitBridge: NSObject, CXProviderDelegate, @unchecked Sendable {
    static let shared = CallKitBridge()

    private let provider: CXProvider
    private let controller = CXCallController()
    private let lock = NSLock()
    private var uuids: [String: UUID] = [:]
    private var reported: Set<String> = []
    private var videoCalls: Set<String> = []

    /// CallKit (or the in-app button through CallKit) answered `callId`.
    var onAnswer: ((String) -> Void)?
    /// The person ended / declined `callId` from CallKit (or the in-app button through CallKit).
    var onEnd: ((String) -> Void)?
    /// Mute changed from the system UI.
    var onMute: ((String, Bool) -> Void)?
    /// CallKit reset (all calls gone).
    var onReset: (() -> Void)?

    private override init() {
        let config = CXProviderConfiguration()
        config.supportsVideo = true
        config.maximumCallGroups = 1
        config.maximumCallsPerCallGroup = 1
        config.supportedHandleTypes = [.generic]
        config.includesCallsInRecents = false
        if let icon = UIImage(named: "CallKitIcon")?.pngData() { config.iconTemplateImageData = icon }
        provider = CXProvider(configuration: config)
        super.init()
        provider.setDelegate(self, queue: nil) // main queue
        // WebRTC must not start the audio unit until CallKit activated the session.
        let rtc = RTCAudioSession.sharedInstance()
        rtc.useManualAudio = true
        rtc.isAudioEnabled = false
    }

    // MARK: ids

    /// The CallKit UUID for a Hey call id (the same one every time).
    func uuid(for callId: String) -> UUID {
        lock.lock()
        defer { lock.unlock() }
        if let u = uuids[callId] { return u }
        let u = UUID(uuidString: callId) ?? UUID()
        uuids[callId] = u
        return u
    }

    /// The Hey call id for a CallKit UUID.
    func callId(for uuid: UUID) -> String? {
        lock.lock()
        defer { lock.unlock() }
        return uuids.first { $0.value == uuid }?.key
    }

    /// True once `callId` was reported to CallKit (and not ended yet).
    func isReported(_ callId: String) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return reported.contains(callId)
    }

    private func markReported(_ callId: String, _ on: Bool) {
        lock.lock()
        if on { reported.insert(callId) } else { reported.remove(callId); uuids[callId] = nil }
        lock.unlock()
    }

    /// The caller's name as the system shows it: their name only in "Sender" notification mode.
    static func displayName(_ name: String?) -> String {
        let mode = UserDefaults.standard.string(forKey: PrefKey.notifyMode) ?? NotifyMode.hidden.rawValue
        if mode == NotifyMode.sender.rawValue, let n = name?.trimmingCharacters(in: .whitespaces), !n.isEmpty { return n }
        return "Hey call"
    }

    // MARK: reporting

    /// Shows the system incoming-call UI. Call at once (PushKit requires it); `completion` gets CallKit's error, if any.
    func reportIncoming(callId: String, name: String?, video: Bool, completion: ((Error?) -> Void)? = nil) {
        let u = uuid(for: callId)
        let update = CXCallUpdate()
        let shown = Self.displayName(name)
        update.remoteHandle = CXHandle(type: .generic, value: shown)
        update.localizedCallerName = shown
        update.hasVideo = video
        update.supportsHolding = false
        update.supportsGrouping = false
        update.supportsUngrouping = false
        update.supportsDTMF = false
        markReported(callId, true)
        lock.lock(); if video { videoCalls.insert(callId) } else { videoCalls.remove(callId) }; lock.unlock()
        provider.reportNewIncomingCall(with: u, update: update) { [weak self] error in
            if let error, (error as? CXErrorCodeIncomingCallError)?.code != .callUUIDAlreadyExists {
                self?.markReported(callId, false)
            }
            completion?(error)
        }
    }

    /// Starts an outgoing call in CallKit (status bar, audio session). `failed` runs if CallKit refused.
    func startOutgoing(callId: String, name: String?, video: Bool, failed: @escaping () -> Void) {
        let u = uuid(for: callId)
        let shown = Self.displayName(name)
        let action = CXStartCallAction(call: u, handle: CXHandle(type: .generic, value: shown))
        action.isVideo = video
        action.contactIdentifier = nil
        markReported(callId, true)
        controller.request(CXTransaction(action: action)) { [weak self] error in
            guard error != nil else { return }
            self?.markReported(callId, false)
            DispatchQueue.main.async { failed() }
        }
    }

    /// ICE connected: the system call timer starts.
    func reportConnected(callId: String, outgoing: Bool) {
        guard outgoing, isReported(callId) else { return }
        provider.reportOutgoingCall(with: uuid(for: callId), connectedAt: Date())
    }

    /// The call ended without a CallKit action from this phone (remote hang-up, answered elsewhere, missed…).
    func reportEnded(callId: String, reason: CXCallEndedReason) {
        guard isReported(callId) else { return }
        provider.reportCall(with: uuid(for: callId), endedAt: Date(), reason: reason)
        markReported(callId, false)
    }

    // MARK: requests from the app's own buttons (keeps CallKit in step)

    /// Ask CallKit to end `callId`; `fallback` runs if CallKit can't (not reported, or an error).
    func requestEnd(callId: String, fallback: @escaping () -> Void) {
        guard isReported(callId) else { fallback(); return }
        controller.request(CXTransaction(action: CXEndCallAction(call: uuid(for: callId)))) { error in
            if error != nil { DispatchQueue.main.async { fallback() } }
        }
    }

    /// Ask CallKit to answer `callId`; `fallback` runs if CallKit can't.
    func requestAnswer(callId: String, fallback: @escaping () -> Void) {
        guard isReported(callId) else { fallback(); return }
        controller.request(CXTransaction(action: CXAnswerCallAction(call: uuid(for: callId)))) { error in
            if error != nil { DispatchQueue.main.async { fallback() } }
        }
    }

    /// Keep the system mute state in step with the in-app button.
    func requestMute(callId: String, muted: Bool) {
        guard isReported(callId) else { return }
        controller.request(CXTransaction(action: CXSetMutedCallAction(call: uuid(for: callId), muted: muted))) { _ in }
    }

    // MARK: audio

    /// Voice or video chat mode, Bluetooth allowed. Called before CallKit activates the session.
    static func configureAudio(video: Bool) {
        let s = RTCAudioSession.sharedInstance()
        s.lockForConfiguration()
        defer { s.unlockForConfiguration() }
        try? s.setCategory(.playAndRecord, mode: video ? .videoChat : .voiceChat, options: [.allowBluetooth])
    }

    // MARK: CXProviderDelegate (main queue)

    func providerDidReset(_ provider: CXProvider) {
        lock.lock()
        reported.removeAll()
        uuids.removeAll()
        lock.unlock()
        onReset?()
    }

    func provider(_ provider: CXProvider, perform action: CXStartCallAction) {
        Self.configureAudio(video: action.isVideo)
        provider.reportOutgoingCall(with: action.callUUID, startedConnectingAt: nil)
        action.fulfill()
    }

    func provider(_ provider: CXProvider, perform action: CXAnswerCallAction) {
        guard let id = callId(for: action.callUUID) else { action.fail(); return }
        lock.lock(); let video = videoCalls.contains(id); lock.unlock()
        Self.configureAudio(video: video)
        onAnswer?(id)
        action.fulfill()
    }

    func provider(_ provider: CXProvider, perform action: CXEndCallAction) {
        if let id = callId(for: action.callUUID) {
            markReported(id, false)
            onEnd?(id)
        }
        action.fulfill()
    }

    func provider(_ provider: CXProvider, perform action: CXSetMutedCallAction) {
        if let id = callId(for: action.callUUID) { onMute?(id, action.isMuted) }
        action.fulfill()
    }

    func provider(_ provider: CXProvider, didActivate audioSession: AVAudioSession) {
        let rtc = RTCAudioSession.sharedInstance()
        rtc.audioSessionDidActivate(audioSession)
        rtc.isAudioEnabled = true
    }

    func provider(_ provider: CXProvider, didDeactivate audioSession: AVAudioSession) {
        let rtc = RTCAudioSession.sharedInstance()
        rtc.audioSessionDidDeactivate(audioSession)
        rtc.isAudioEnabled = false
    }
}
