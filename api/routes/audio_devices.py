"""List microphone and loopback audio devices via sounddevice (PortAudio)."""
from __future__ import annotations

import logging
import platform
from fastapi import APIRouter
from ..models import AudioDeviceOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# Keywords that identify a device as a loopback / virtual capture device
_LOOPBACK_KEYWORDS = (
    "blackhole",
    "loopback",
    "soundflower",
    "virtual",
    "stereo mix",
    "what u hear",
    "cable output",
    "vb-audio",
    "wasapi",          # Windows WASAPI loopback
    "monitor of",      # Linux PulseAudio monitor
)

# Keywords for devices that are clearly output-only helpers we should skip
_SKIP_KEYWORDS = (
    "speakers",
    "headphones",
    "hdmi",
    "displayport",
)


@router.get("/devices", response_model=list[AudioDeviceOut])
def list_devices():
    """Return all microphone and loopback audio devices."""
    try:
        import sounddevice as sd
        return _list_via_sounddevice(sd)
    except ImportError:
        logger.warning("sounddevice not installed — device list empty")
    except Exception as exc:
        logger.warning(f"Device enumeration failed: {exc}")
    return []


def _list_via_sounddevice(sd) -> list[AudioDeviceOut]:
    devices: list[AudioDeviceOut] = []
    seen_names: set[str] = set()

    raw = sd.query_devices()
    # sd.query_devices() returns a list-like of DeviceInfo dicts
    device_list = [raw[i] for i in range(len(raw))]

    for idx, dev in enumerate(device_list):
        name: str = dev["name"].strip()
        n_in: int  = int(dev["max_input_channels"])
        n_out: int = int(dev["max_output_channels"])

        # Skip pure output devices
        if n_in == 0:
            continue

        # Deduplicate by name (PortAudio can list the same hw device twice)
        key = name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)

        dev_id = str(idx)

        if _is_loopback(name):
            devices.append(AudioDeviceOut(
                id=f"loopback:{dev_id}",
                name=name,
                channels=n_in,
                type="loopback",
            ))
        else:
            devices.append(AudioDeviceOut(
                id=dev_id,
                name=name,
                channels=n_in,
                type="mic",
            ))

    # On macOS, also probe for BlackHole via CoreAudio directly in case
    # PortAudio missed it (can happen on macOS 15+ before first reboot)
    if platform.system() == "Darwin":
        _inject_macos_virtual_devices(devices, seen_names)

    return devices


def _is_loopback(name: str) -> bool:
    n = name.lower()
    return any(k in n for k in _LOOPBACK_KEYWORDS)


def _inject_macos_virtual_devices(
    devices: list[AudioDeviceOut],
    seen_names: set[str],
) -> None:
    """
    Use CoreAudio directly (via ctypes) to find virtual audio devices that
    PortAudio may not expose — particularly BlackHole on macOS 13+.
    """
    try:
        import ctypes
        CoreAudio = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreAudio.framework/CoreAudio"
        )
        CoreFoundation = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )

        class _PropAddr(ctypes.Structure):
            _fields_ = [("sel", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("elem", ctypes.c_uint32)]

        kSysObj              = ctypes.c_uint32(1)
        kDevices             = _PropAddr(0x64657623, 0x676c6f62, 0)  # 'dev#','glob'
        kInputChannels       = _PropAddr(0x6368616e, 0x696e7075, 0)  # 'chan','inpu'
        kOutputChannels      = _PropAddr(0x6368616e, 0x6f757470, 0)  # 'chan','outp'

        sz = ctypes.c_uint32(0)
        CoreAudio.AudioObjectGetPropertyDataSize(
            kSysObj, ctypes.byref(kDevices), 0, None, ctypes.byref(sz))
        n = sz.value // 4
        buf = (ctypes.c_uint32 * n)()
        CoreAudio.AudioObjectGetPropertyData(
            kSysObj, ctypes.byref(kDevices), 0, None, ctypes.byref(sz), buf)

        for dev_id in buf:
            # Get name
            name_prop = _PropAddr(0x6c6e616d, 0x676c6f62, 0)  # 'lnam','glob'
            cf_str    = ctypes.c_void_p(0)
            name_sz   = ctypes.c_uint32(ctypes.sizeof(ctypes.c_void_p))
            CoreAudio.AudioObjectGetPropertyData(
                ctypes.c_uint32(dev_id), ctypes.byref(name_prop),
                0, None, ctypes.byref(name_sz), ctypes.byref(cf_str))
            raw_buf = ctypes.create_string_buffer(256)
            CoreFoundation.CFStringGetCString(cf_str, raw_buf, 256, 0x08000100)
            name = raw_buf.value.decode(errors="replace").strip()
            if not name:
                continue

            key = name.lower()
            if key in seen_names:
                continue  # Already found via PortAudio

            # Get input channel count
            in_sz = ctypes.c_uint32(4)
            in_ch = ctypes.c_uint32(0)
            CoreAudio.AudioObjectGetPropertyData(
                ctypes.c_uint32(dev_id), ctypes.byref(kInputChannels),
                0, None, ctypes.byref(in_sz), ctypes.byref(in_ch))

            if in_ch.value == 0:
                continue  # Pure output device

            seen_names.add(key)
            if _is_loopback(name):
                devices.append(AudioDeviceOut(
                    id=f"loopback:ca:{dev_id}",
                    name=name,
                    channels=int(in_ch.value),
                    type="loopback",
                ))
            else:
                devices.append(AudioDeviceOut(
                    id=f"ca:{dev_id}",
                    name=name,
                    channels=int(in_ch.value),
                    type="mic",
                ))

    except Exception as exc:
        logger.debug(f"CoreAudio direct probe failed (non-fatal): {exc}")
