import CoreGraphics
import Foundation
import ImageIO
import OpenPACore
import Vision

/// Reads the words in a picture on this Mac (Apple's Vision, no network).
/// Only asked for when a model gets no pictures and the app in front lists
/// almost no controls (src/openpa/screen_text.py).
enum ScreenTextReader {
    static let most = 120

    static func read(jpeg: Data) -> [ScreenTextLine] {
        guard let source = CGImageSourceCreateWithData(jpeg as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { return [] }
        let ask = VNRecognizeTextRequest()
        ask.recognitionLevel = .accurate
        ask.usesLanguageCorrection = false  // names, numbers and codes stay as they are
        ask.automaticallyDetectsLanguage = true
        guard (try? VNImageRequestHandler(cgImage: image).perform([ask])) != nil else { return [] }
        let size = CGSize(width: image.width, height: image.height)
        let lines = (ask.results ?? []).compactMap { r -> ScreenTextLine? in
            guard let best = r.topCandidates(1).first, best.confidence >= 0.3 else { return nil }
            // Vision counts from the bottom left, in parts of the picture.
            let b = r.boundingBox
            return ScreenTextLine(text: String(best.string.prefix(200)), x: Int(b.minX * size.width),
                                  y: Int((1 - b.maxY) * size.height), w: max(1, Int(b.width * size.width)),
                                  h: max(1, Int(b.height * size.height)))
        }
        return Array(lines.sorted { ($0.y, $0.x) < ($1.y, $1.x) }.prefix(most))
    }
}
