import AVFoundation
import Foundation
import OpenPAClient
import OpenPACore

/// `openpa-client transcribe FILE.wav...`: recordings through the app's own
/// push to talk (`PushToTalk` + `AppleDictation`), one JSON line each. Files
/// only: no microphone is opened and nothing is sent. benchmarks/speech uses it.
enum Transcribe {
    struct Row: Encodable {
        var path: String
        var heard: String
        var confidence: Double?
        var alternatives: [String] = []
        var clipped: Bool
        var ms: Double  // from the release of the keys to the text
        var failed: Bool
    }

    static func run(_ args: Args) {
        let locale = Locale(identifier: args.options["locale"] ?? "en-US")
        let fast = args.flags.contains("fast")
        guard !args.positional.isEmpty else { fail("transcribe needs at least one WAV file") }
        Task {
            let dictation = AppleDictation()
            dictation.words = BrainLaunch.Voice.words(args.options["words"] ?? "")
            guard await dictation.prepare(locale) else { fail("macOS dictation is not ready for \(locale.identifier)") }
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
            for path in args.positional {
                guard let pcm = pcm24k(path) else { fail("cannot read \(path)") }
                let row = await transcribe(pcm, path, dictation, locale, realTime: !fast)
                if let line = try? encoder.encode(row) { print(String(decoding: line, as: UTF8.self)) }
                fflush(stdout)
            }
            exit(0)
        }
        dispatchMain()
    }

    /// Fed in the microphone's 40 ms chunks, by default at the speed they were said.
    static func transcribe(_ pcm: Data, _ path: String, _ dictation: Dictation, _ locale: Locale, realTime: Bool) async -> Row {
        let talk = PushToTalk()
        talk.begin(dictation.begin(locale), route: .here)
        let began = ContinuousClock.now
        var said = Duration.zero
        for start in stride(from: 0, to: pcm.count, by: 1920) {
            let chunk = pcm.subdata(in: start..<min(start + 1920, pcm.count))
            said += .microseconds(chunk.count * 1_000_000 / 48_000)
            if realTime { try? await Task.sleep(until: began + said) }
            talk.keep(chunk)
        }
        talk.end(pointer: .zero)
        let released = ContinuousClock.now
        let outcome = await talk.finish()
        let ms = (ContinuousClock.now - released) / .milliseconds(1)
        var row = Row(path: path, heard: "", clipped: talk.release?.clipped ?? false, ms: ms, failed: outcome == .failed)
        if case .heard(let h) = outcome { (row.heard, row.confidence, row.alternatives) = (h.text, h.confidence, h.alternatives) }
        return row
    }

    /// 24 kHz mono PCM16, as the microphone's converter gives it.
    static func pcm24k(_ path: String) -> Data? {
        guard let file = try? AVAudioFile(forReading: URL(fileURLWithPath: path), commonFormat: .pcmFormatInt16, interleaved: true),
              file.processingFormat.sampleRate == 24_000, file.processingFormat.channelCount == 1,
              let buffer = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(file.length)),
              (try? file.read(into: buffer)) != nil, let samples = buffer.int16ChannelData else { return nil }
        return Data(bytes: samples[0], count: Int(buffer.frameLength) * 2)
    }
}
