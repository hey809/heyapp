import AVFoundation
import Foundation
import WebRTC

/**
 * One WebRTC call — the iPhone side of Android's calls/CallManager.kt and the web's src/calls/engine.js, with the
 * same signalling so all three interoperate:
 * - tracks: one audio track "hey-audio" (+ "hey-video" for video calls) in stream "hey-stream", Unified Plan;
 * - the CALLER creates the offer only after the server says "answered" (`makeOffer`), the callee answers it;
 * - `offer` / `answer` data: `{"type": "offer"|"answer", "sdp": "…"}`; `ice`: `{"candidate", "sdpMid", "sdpMLineIndex"}`;
 * - ICE candidates are buffered until the remote description is set; only the FIRST offer is used (the caller's other
 *   devices may offer too); an answer is applied only in have-local-offer.
 * Media goes phone to phone (DTLS-SRTP); the server only relays signalling.
 *
 * Main-actor object; WebRTC calls back on its own threads and every callback hops to the main actor.
 */
@MainActor
final class CallEngine: ObservableObject {
    enum Role { case caller, callee }
    enum Phase: Equatable { case preparing, waiting, connecting, connected, reconnecting, ended }

    @Published private(set) var phase: Phase = .preparing
    @Published private(set) var connectedAt: Date?
    @Published private(set) var localVideo: RTCVideoTrack?
    @Published private(set) var remoteVideo: RTCVideoTrack?
    /// Remote frames arrived within the last 1.5 s (false when their camera is off).
    @Published private(set) var remoteVideoLive = false
    @Published private(set) var muted = false
    @Published private(set) var cameraOff = false
    @Published private(set) var speaker = false
    @Published private(set) var frontCamera = true

    let callId: String
    let role: Role
    let video: Bool
    private let sendSignal: (String, JSONValue) -> Void
    private let onLost: () -> Void

    private static let fallbackIce = [IceServer(urls: ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"], username: nil, credential: nil)]
    private static var sharedFactory: RTCPeerConnectionFactory?
    private static var factory: RTCPeerConnectionFactory {
        if let f = sharedFactory { return f }
        RTCInitializeSSL()
        let f = RTCPeerConnectionFactory(encoderFactory: RTCDefaultVideoEncoderFactory(), decoderFactory: RTCDefaultVideoDecoderFactory())
        sharedFactory = f
        return f
    }

    private var pc: RTCPeerConnection?
    private let observer = PeerObserver()
    private var audioTrack: RTCAudioTrack?
    private var videoSource: RTCVideoSource?
    private var capturer: RTCCameraVideoCapturer?
    private var remoteSet = false
    private var pendingIce: [RTCIceCandidate] = []
    private var pendingOffer: String?
    private var offerWanted = false
    private var offered = false
    private var answeredOffer = false
    private var failTask: Task<Void, Never>?
    private var watchTask: Task<Void, Never>?
    private let frames = FrameWatch()

    init(callId: String, role: Role, video: Bool, sendSignal: @escaping (String, JSONValue) -> Void, onLost: @escaping () -> Void) {
        self.callId = callId
        self.role = role
        self.video = video
        self.sendSignal = sendSignal
        self.onLost = onLost
        speaker = video
        phase = role == .caller ? .waiting : .connecting
    }

    // MARK: setup

    /// Creates the peer connection and local tracks. Microphone (and camera for video) must already be allowed.
    func prepare(ice: [IceServer]) {
        guard pc == nil, phase != .ended else { return }
        let config = RTCConfiguration()
        config.iceServers = (ice.isEmpty ? Self.fallbackIce : ice).map { s in
            RTCIceServer(urlStrings: s.urls, username: s.username?.isEmpty == false ? s.username : nil,
                         credential: s.credential?.isEmpty == false ? s.credential : nil)
        }
        config.sdpSemantics = .unifiedPlan
        config.bundlePolicy = .maxBundle
        config.continualGatheringPolicy = .gatherContinually
        let constraints = RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: ["DtlsSrtpKeyAgreement": "true"])
        wireObserver()
        guard let connection = Self.factory.peerConnection(with: config, constraints: constraints, delegate: observer) else {
            lost()
            return
        }
        pc = connection

        let source = Self.factory.audioSource(with: RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: nil))
        let mic = Self.factory.audioTrack(with: source, trackId: "hey-audio")
        mic.isEnabled = !muted
        _ = connection.add(mic, streamIds: ["hey-stream"])
        audioTrack = mic

        if video {
            let vs = Self.factory.videoSource()
            videoSource = vs
            capturer = RTCCameraVideoCapturer(delegate: vs)
            let track = Self.factory.videoTrack(with: vs, trackId: "hey-video")
            _ = connection.add(track, streamIds: ["hey-stream"])
            localVideo = track
            startCapture()
        }
        applySpeaker()

        if let offer = pendingOffer {
            pendingOffer = nil
            handleOffer(offer)
        }
        if offerWanted {
            offerWanted = false
            makeOffer()
        }
    }

    private func wireObserver() {
        observer.onCandidate = { [weak self] c in
            let data: JSONValue = .object([
                "candidate": .string(c.sdp),
                "sdpMid": c.sdpMid.map { JSONValue.string($0) } ?? JSONValue.null,
                "sdpMLineIndex": .int(Int64(c.sdpMLineIndex)),
            ])
            Task { @MainActor in self?.signal("ice", data) }
        }
        observer.onIceState = { [weak self] state in
            Task { @MainActor in self?.iceChanged(state) }
        }
        observer.onRemoteTrack = { [weak self] track in
            Task { @MainActor in self?.remoteTrack(track) }
        }
    }

    private func signal(_ name: String, _ data: JSONValue) {
        guard phase != .ended else { return }
        sendSignal(name, data)
    }

    // MARK: signalling

    /// Caller: the other side answered — send the offer (now, or as soon as the connection exists).
    func makeOffer() {
        guard role == .caller, !offered, phase != .ended else { return }
        guard let pc else { offerWanted = true; return }
        offered = true
        phase = .connecting
        pc.offer(for: RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: nil)) { [weak self] sdp, error in
            Task { @MainActor in
                guard let self else { return }
                guard let sdp, error == nil, let pc = self.pc else { self.lost(); return }
                pc.setLocalDescription(sdp) { err in
                    Task { @MainActor in
                        if err != nil { self.lost(); return }
                        self.signal("offer", .object(["type": .string("offer"), "sdp": .string(sdp.sdp)]))
                    }
                }
            }
        }
    }

    /// A signal relayed by the server for this call.
    func onSignal(_ signal: String, _ data: JSONValue?) {
        guard phase != .ended else { return }
        switch signal {
        case "offer":
            // Only the first offer, and only on the answering side.
            guard role == .callee, let sdp = data?["sdp"]?.string, !answeredOffer, pendingOffer == nil, !remoteSet else { return }
            if pc == nil { pendingOffer = sdp } else { handleOffer(sdp) }
        case "answer":
            guard role == .caller, let pc, let sdp = data?["sdp"]?.string, pc.signalingState == .haveLocalOffer else { return }
            pc.setRemoteDescription(RTCSessionDescription(type: .answer, sdp: sdp)) { [weak self] err in
                Task { @MainActor in if err == nil { self?.drainIce() } }
            }
        case "ice":
            guard let text = data?["candidate"]?.string, !text.isEmpty else { return }
            let mid = data?["sdpMid"]?.string
            let index = Int32(data?["sdpMLineIndex"]?.int ?? 0)
            let candidate = RTCIceCandidate(sdp: text, sdpMLineIndex: index, sdpMid: mid)
            if let pc, remoteSet {
                pc.add(candidate) { _ in }
            } else {
                pendingIce.append(candidate)
            }
        default:
            break
        }
    }

    private func handleOffer(_ sdp: String) {
        guard let pc, !answeredOffer else { return }
        answeredOffer = true
        phase = .connecting
        pc.setRemoteDescription(RTCSessionDescription(type: .offer, sdp: sdp)) { [weak self] err in
            Task { @MainActor in
                guard let self else { return }
                if err != nil { self.lost(); return }
                self.drainIce()
                guard let pc = self.pc else { return }
                pc.answer(for: RTCMediaConstraints(mandatoryConstraints: nil, optionalConstraints: nil)) { sdp, error in
                    Task { @MainActor in
                        guard let sdp, error == nil, let pc = self.pc else { self.lost(); return }
                        pc.setLocalDescription(sdp) { err in
                            Task { @MainActor in
                                if err != nil { self.lost(); return }
                                self.signal("answer", .object(["type": .string("answer"), "sdp": .string(sdp.sdp)]))
                            }
                        }
                    }
                }
            }
        }
    }

    private func drainIce() {
        remoteSet = true
        guard let pc else { return }
        let list = pendingIce
        pendingIce = []
        for c in list { pc.add(c) { _ in } }
    }

    // MARK: state

    private func iceChanged(_ s: RTCIceConnectionState) {
        guard phase != .ended else { return }
        switch s {
        case .checking:
            if phase != .connected && phase != .reconnecting { phase = .connecting }
        case .connected, .completed:
            failTask?.cancel()
            if connectedAt == nil {
                connectedAt = Date()
                CallKitBridge.shared.reportConnected(callId: callId, outgoing: role == .caller)
            }
            phase = .connected
        case .disconnected:
            phase = .reconnecting
            // Give the network a moment (Wi-Fi ↔ cellular); ICE moves to "failed" by itself if it can't recover.
            failTask?.cancel()
            failTask = Task { [weak self] in
                try? await Task.sleep(nanoseconds: 20_000_000_000)
                guard let self, !Task.isCancelled, self.phase == .reconnecting else { return }
                self.lost()
            }
        case .failed:
            lost()
        default:
            break
        }
    }

    private func remoteTrack(_ track: RTCMediaStreamTrack) {
        guard let v = track as? RTCVideoTrack, remoteVideo !== v else { return }
        remoteVideo?.remove(frames)
        remoteVideo = v
        v.add(frames)
        watchTask?.cancel()
        watchTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 500_000_000)
                guard let self else { return }
                let live = Date().timeIntervalSince(self.frames.lastFrameAt) < 1.5
                if live != self.remoteVideoLive { self.remoteVideoLive = live }
            }
        }
    }

    private func lost() {
        guard phase != .ended else { return }
        onLost()
    }

    // MARK: controls

    func setMuted(_ on: Bool) {
        muted = on
        audioTrack?.isEnabled = !on
    }

    func toggleCamera() {
        guard video else { return }
        cameraOff.toggle()
        localVideo?.isEnabled = !cameraOff
        if cameraOff { capturer?.stopCapture() } else { startCapture() }
    }

    func switchCamera() {
        guard video, let capturer else { return }
        frontCamera.toggle()
        capturer.stopCapture { [weak self] in
            Task { @MainActor in self?.startCapture() }
        }
    }

    func toggleSpeaker() {
        speaker.toggle()
        applySpeaker()
    }

    private func applySpeaker() {
        let s = RTCAudioSession.sharedInstance()
        s.lockForConfiguration()
        defer { s.unlockForConfiguration() }
        try? s.overrideOutputAudioPort(speaker ? .speaker : .none)
    }

    private func startCapture() {
        guard let capturer, !cameraOff, phase != .ended else { return }
        let devices = RTCCameraVideoCapturer.captureDevices()
        let wanted: AVCaptureDevice.Position = frontCamera ? .front : .back
        guard let device = devices.first(where: { $0.position == wanted }) ?? devices.first else { return }
        // About 640 px wide, like Android (640×480 @ 24 fps): light on battery and on the uplink.
        let formats = RTCCameraVideoCapturer.supportedFormats(for: device)
        let target: Int32 = 640
        guard let format = formats.min(by: { a, b in
            abs(CMVideoFormatDescriptionGetDimensions(a.formatDescription).width - target)
                < abs(CMVideoFormatDescriptionGetDimensions(b.formatDescription).width - target)
        }) else { return }
        let maxFps = format.videoSupportedFrameRateRanges.map(\.maxFrameRate).max() ?? 24
        capturer.startCapture(with: device, format: format, fps: Int(min(24, maxFps)))
    }

    /// Tears everything down. Safe to call more than once.
    func end() {
        guard phase != .ended else { return }
        phase = .ended
        failTask?.cancel()
        watchTask?.cancel()
        capturer?.stopCapture()
        capturer = nil
        remoteVideo?.remove(frames)
        remoteVideo = nil
        localVideo = nil
        audioTrack = nil
        videoSource = nil
        observer.onCandidate = nil
        observer.onIceState = nil
        observer.onRemoteTrack = nil
        pc?.close()
        pc = nil
        pendingIce = []
        pendingOffer = nil
        let s = RTCAudioSession.sharedInstance()
        s.lockForConfiguration()
        try? s.overrideOutputAudioPort(.none)
        s.unlockForConfiguration()
    }
}

/// RTCPeerConnectionDelegate on WebRTC's signalling thread; forwards what the engine needs.
final class PeerObserver: NSObject, RTCPeerConnectionDelegate, @unchecked Sendable {
    var onCandidate: ((RTCIceCandidate) -> Void)?
    var onIceState: ((RTCIceConnectionState) -> Void)?
    var onRemoteTrack: ((RTCMediaStreamTrack) -> Void)?

    func peerConnection(_ peerConnection: RTCPeerConnection, didChange stateChanged: RTCSignalingState) {}

    func peerConnection(_ peerConnection: RTCPeerConnection, didAdd stream: RTCMediaStream) {
        for t in stream.videoTracks { onRemoteTrack?(t) }
    }

    func peerConnection(_ peerConnection: RTCPeerConnection, didRemove stream: RTCMediaStream) {}

    func peerConnectionShouldNegotiate(_ peerConnection: RTCPeerConnection) {}

    func peerConnection(_ peerConnection: RTCPeerConnection, didChange newState: RTCIceConnectionState) {
        onIceState?(newState)
    }

    func peerConnection(_ peerConnection: RTCPeerConnection, didChange newState: RTCIceGatheringState) {}

    func peerConnection(_ peerConnection: RTCPeerConnection, didGenerate candidate: RTCIceCandidate) {
        onCandidate?(candidate)
    }

    func peerConnection(_ peerConnection: RTCPeerConnection, didRemove candidates: [RTCIceCandidate]) {}

    func peerConnection(_ peerConnection: RTCPeerConnection, didOpen dataChannel: RTCDataChannel) {}

    func peerConnection(_ peerConnection: RTCPeerConnection, didAdd rtpReceiver: RTCRtpReceiver, streams mediaStreams: [RTCMediaStream]) {
        if let t = rtpReceiver.track { onRemoteTrack?(t) }
    }
}

/// Counts remote frames (to show the avatar when their camera is off). Called on WebRTC's render thread.
final class FrameWatch: NSObject, RTCVideoRenderer, @unchecked Sendable {
    private let lock = NSLock()
    private var last = Date.distantPast

    var lastFrameAt: Date { lock.lock(); defer { lock.unlock() }; return last }

    func setSize(_ size: CGSize) {}

    func renderFrame(_ frame: RTCVideoFrame?) {
        guard frame != nil else { return }
        lock.lock()
        last = Date()
        lock.unlock()
    }
}
