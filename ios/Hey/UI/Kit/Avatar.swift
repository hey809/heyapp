import SwiftUI

/// The avatar tones (same 8 as Android).
private let avatarTones: [Color] = [
    Color(hex: 0xDCE4F5), Color(hex: 0xD9EBE4), Color(hex: 0xF1E1D3), Color(hex: 0xE4E0F0),
    Color(hex: 0xD7E8EF), Color(hex: 0xEFE6D2), Color(hex: 0xE6E9EE), Color(hex: 0xDDE9D6),
]

/// A steady colour per person — Java's `String.hashCode` (UTF-16), so a person gets the same tone as on Android.
func toneFor(_ id: String) -> Color {
    var h: Int32 = 0
    for unit in id.utf16 { h = h &* 31 &+ Int32(unit) }
    return avatarTones[Int(h & 0x7FFFFFFF) % avatarTones.count]
}

/// Initials on a tone, with an optional online dot.
struct Avatar: View {
    let initials: String
    var tone: Color = HeyColors.ground
    var size: CGFloat = 44
    var online: Bool = false
    var ring: Color = .white

    var body: some View {
        Circle().fill(tone)
            .frame(width: size, height: size)
            .overlay(
                Text(initials)
                    // Night 3: fixed size — part of the picture (VoiceOver reads the name), and with Dynamic Type it
                    // grew past the circle at the accessibility sizes ("R…").
                    .font(.custom(HeyFont.figtreeName(.semibold), fixedSize: size * 0.36))
                    .foregroundColor(HeyColors.inkSoft)
            )
            .overlay(alignment: .bottomTrailing) {
                if online { OnlineDot(size: size, ring: ring) }
            }
            .accessibilityHidden(true)
    }
}

/// The green online dot with a white border at the bottom-right of the avatar, sized for an avatar of `size`.
struct OnlineDot: View {
    let size: CGFloat
    var ring: Color = .white

    var body: some View {
        let dot = max(11, size * 0.26)
        let border: CGFloat = max(2, dot * 0.18)
        Circle().fill(HeyColors.online)
            .frame(width: dot - border * 2, height: dot - border * 2)
            .padding(border)
            .background(Circle().fill(ring))
            .accessibilityHidden(true) // the avatar around it says "online" (AvatarImage / the row it sits in)
    }
}

/**
 * Someone's (or a group's) photo if they have one, otherwise their initials on a tone. The photo is fetched with the
 * bearer token by AppModel (`avatar(userId:)` / `groupAvatar(groupId:)`), downsampled and cached in memory; it reloads
 * when `model.avatarVersion` changes (after a photo change).
 */
struct AvatarImage: View {
    @EnvironmentObject private var model: AppModel
    let id: String
    let name: String
    let hasPhoto: Bool
    var isGroup: Bool = false
    var size: CGFloat = 44
    var online: Bool = false
    var ring: Color = .white
    @State private var image: UIImage?

    /// A user avatar (`isGroup` for a group photo).
    init(id: String, name: String, hasPhoto: Bool, isGroup: Bool = false, size: CGFloat = 44, online: Bool = false, ring: Color = .white) {
        self.id = id; self.name = name; self.hasPhoto = hasPhoto; self.isGroup = isGroup
        self.size = size; self.online = online; self.ring = ring
    }

    /// Whether the other person's photo visibility allows this user to see it.
    private var photoAllowed: Bool {
        guard hasPhoto, !isGroup else { return hasPhoto }
        // My own avatar is always visible.
        if model.isSelf(id) { return true }
        let contact = model.contact(id)
        let vis = contact?.profilePhotoVisibility ?? "everyone"
        switch vis {
        case "nobody": return false
        case "connections": return model.isConnected(id)
        default: return true
        }
    }

    var body: some View {
        Group {
            if let image, photoAllowed {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: size, height: size)
                    .clipShape(Circle())
                    .overlay(alignment: .bottomTrailing) {
                        if online { OnlineDot(size: size, ring: ring) }
                    }
            } else {
                Avatar(initials: initialsOf(name), tone: toneFor(id), size: size, online: online, ring: ring)
            }
        }
        .accessibilityElement()
        // `accessibilityElement()` ignores the children, so the dot's own "online" label never reached VoiceOver:
        // being online was a green dot and nothing else. It is said here instead.
        .accessibilityLabel(online ? "\(name), online" : name)
        .task(id: "\(id)|\(hasPhoto)|\(model.avatarVersion)") {
            guard photoAllowed else { image = nil; return }
            image = isGroup ? await model.groupAvatar(groupId: id) : await model.avatar(userId: id)
        }
    }
}
