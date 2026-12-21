@_exported import SwiftUI
public struct PhotosPickerItem: Hashable { public func loadTransferable<T: Transferable>(type: T.Type) async throws -> T? { nil } }
public struct PHPickerFilter { public static let images = PHPickerFilter(), videos = PHPickerFilter()
    public static func any(of filters: [PHPickerFilter]) -> PHPickerFilter { PHPickerFilter() } }
extension View {
    public func photosPicker(isPresented: Binding<Bool>, selection: Binding<PhotosPickerItem?>, matching filter: PHPickerFilter? = nil) -> some View { _M<Self>() }
}
public struct PhotosPicker<Label: View>: View {
    public init(selection: Binding<PhotosPickerItem?>, matching filter: PHPickerFilter? = nil, @ViewBuilder label: () -> Label) {}
    public var body: Never { fatalError() }
}

// Night 3 pass 2 (IU1): `PhotosPickerItem.supportedContentTypes` (iOS 16).
import UniformTypeIdentifiers
extension PhotosPickerItem { public var supportedContentTypes: [UTType] { [] } }
