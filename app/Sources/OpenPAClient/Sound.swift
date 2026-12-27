import CoreAudio

/// Switches the sound off or on. The mute key only turns it around, so the
/// same words said twice would bring it back (Plane OPA-ai-53).
enum Sound {
    /// Sets it for the speakers or headphones in use, and looks whether it
    /// stuck. False when they have no such switch, as some displays do.
    static func setMuted(_ muted: Bool) -> Bool {
        var device = AudioDeviceID(kAudioObjectUnknown)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        var which = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice,
                                               mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &which, 0, nil, &size, &device) == noErr,
              device != kAudioObjectUnknown else { return false }
        var mute = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyMute, mScope: kAudioObjectPropertyScopeOutput,
                                              mElement: kAudioObjectPropertyElementMain)
        var settable: DarwinBoolean = false
        guard AudioObjectHasProperty(device, &mute), AudioObjectIsPropertySettable(device, &mute, &settable) == noErr, settable.boolValue else { return false }
        var value: UInt32 = muted ? 1 : 0
        size = UInt32(MemoryLayout<UInt32>.size)
        guard AudioObjectSetPropertyData(device, &mute, 0, nil, size, &value) == noErr else { return false }
        var now: UInt32 = 2
        return AudioObjectGetPropertyData(device, &mute, 0, nil, &size, &now) == noErr && (now == 1) == muted
    }
}
