//! Switches the sound off or on for the speakers or headphones in use.

use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
use windows::Win32::Media::Audio::{IMMDeviceEnumerator, MMDeviceEnumerator, eMultimedia, eRender};
use windows::Win32::System::Com::{CLSCTX_ALL, CoCreateInstance};

pub fn set_muted(muted: bool) -> Result<&'static str, String> {
    let set = || -> windows::core::Result<bool> {
        unsafe {
            let all: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
            let volume: IAudioEndpointVolume = all
                .GetDefaultAudioEndpoint(eRender, eMultimedia)?
                .Activate(CLSCTX_ALL, None)?;
            volume.SetMute(muted, std::ptr::null())?;
            Ok(volume.GetMute()?.as_bool() == muted)
        }
    };
    match set() {
        Ok(true) => Ok("system-sound"),
        _ => Err("no_mute: this sound output can't be muted; nothing changed".into()),
    }
}
