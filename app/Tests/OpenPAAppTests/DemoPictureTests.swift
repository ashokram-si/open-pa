import AppKit
import ImageIO
import OpenPACore
import SwiftUI
import Testing
import UniformTypeIdentifiers
@testable import OpenPAApp

/// Draws assets/demo.gif for scripts/demo_picture.py: the app's own receipt
/// view with the receipts of a real run of the demo. Offscreen, no window.
@MainActor struct DemoPictureTests {
    struct Scene: Decodable {
        let say: String
        var files: [String]?
        var receipt: Receipt?
    }

    struct Page: View {
        let scene: Scene
        let model: ReceiptModel
        var body: some View {
            HStack(alignment: .center, spacing: 36) {
                VStack(alignment: .leading, spacing: 14) {
                    Text("Open PA").font(.system(size: 15, weight: .bold)).foregroundStyle(Paper.stamp)
                    Text(scene.say).font(.system(size: 25, weight: .bold)).foregroundStyle(Paper.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("The built-in demo, with sample files. No AI, no login.")
                        .font(.system(size: 14)).foregroundStyle(Paper.ink2).fixedSize(horizontal: false, vertical: true)
                }
                .frame(width: 330, alignment: .leading)
                Group {
                    if let files = scene.files {
                        VStack(alignment: .leading, spacing: 9) {
                            Text("Messy folder").font(.system(size: 15, weight: .bold))
                            ForEach(files, id: \.self) { Text($0).font(.system(size: 14)) }
                        }
                        .foregroundStyle(Paper.ink).padding(18).frame(width: 332, alignment: .leading)
                        .overlay(Rectangle().strokeBorder(Paper.ink, lineWidth: 1))
                    } else {
                        ReceiptCard(model: model).frame(width: 332)
                    }
                }
            }
            .frame(width: 800, height: 620)
            .background(Color(red: 0.96, green: 0.94, blue: 0.89))
            .environment(\.colorScheme, .light)
        }
    }

    @Test(.enabled(if: ProcessInfo.processInfo.environment["OPENPA_DEMO_OUT"] != nil)) func draw() throws {
        let env = ProcessInfo.processInfo.environment
        let scenes = try JSONDecoder().decode([Scene].self, from: Data(contentsOf: URL(fileURLWithPath: #require(env["OPENPA_DEMO_SCENES"]))))
        #expect(scenes.count == 3)
        let out = URL(fileURLWithPath: try #require(env["OPENPA_DEMO_OUT"]))
        let gif = try #require(CGImageDestinationCreateWithURL(out as CFURL, UTType.gif.identifier as CFString, scenes.count, nil))
        CGImageDestinationSetProperties(gif, [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFLoopCount: 0]] as CFDictionary)
        let light = try #require(NSAppearance(named: .aqua))
        for scene in scenes {
            let model = ReceiptModel()
            model.connected(undo: true)
            if let r = scene.receipt { model.received(r) }
            let page = ImageRenderer(content: Page(scene: scene, model: model))
            page.scale = 1.5
            var image: CGImage?
            light.performAsCurrentDrawingAppearance { image = page.cgImage }
            CGImageDestinationAddImage(gif, try #require(image),
                                       [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFDelayTime: 3.5]] as CFDictionary)
        }
        #expect(CGImageDestinationFinalize(gif))
    }
}
