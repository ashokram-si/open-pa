import Testing
@testable import OpenPACore

/// The on-device speech fallback sends nothing, and the disclosure page says so.
@Suite struct OnDeviceSpeechDisclosureTests {
    @Test func theDisclosureNamesAppleSpeechAsOnThisMac() {
        #expect(Disclosure.onDeviceSpeech.contains("Apple's speech recognition does it on this Mac"))
        #expect(Disclosure.onDeviceSpeech.contains("Nothing is sent") && Disclosure.onDeviceSpeech.contains("unless you pick a company"))
    }
}
