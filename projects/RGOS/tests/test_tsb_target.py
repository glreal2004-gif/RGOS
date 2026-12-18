#!/usr/bin/env python3
"""Static regression checks for the TrimUI Brick target."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
script = (ROOT / "scripts/build.sh").read_text()
wrapper = (ROOT / "build.sh").read_text()
device = (ROOT / "distributions/RGOS/src/common/device.h").read_text()
launcher = (ROOT / "work/rgos-frontend/launcher.c").read_text()
workflow = (ROOT / ".github/workflows/build-trimui-brick.yml").read_text()
release = (ROOT / ".github/workflows/release-all-devices.yml").read_text()
doc = (ROOT / "distributions/RGOS/docs/devices/TRIMUI_BRICK.md").read_text()
grab = (ROOT / "tools/grab_kmods.sh").read_text()
assert "trimui-smart-pro|trimui-brick" in script and "KNULLI_SOC=a133" in script
assert "RGOS_DEVICE=tsb" in script and "trimui-brick)" in script
assert "scripts/build.sh" in wrapper and "exec bash" in wrapper
assert "RGOS_DEVICE_TSB" in device and '#define DEV_NAME          "TSB"' in device
assert "#define DEV_HAS_STICKS    0" in device and "DEV_FB_ROT        0" in device
assert "DEV_HAS_STICKS ? SF_BE16 : SF_OFF" in launcher and "CTL_ID" in launcher
assert "RGOS_EVDEV_PAD) && DEV_HAS_STICKS" in launcher
assert "DEVICE: trimui-brick" in workflow and "knulli-a133-trimui-brick-" in workflow
assert "BOOT_FS: raw" in workflow and "BOOT_MMC: '0'" in workflow
assert "boot_fs:" not in workflow and "boot_mmc:" not in workflow
assert "same standard raw KNULLI SD-card image layout" in doc
assert "matrix.device == 'trimui-brick' && 'raw'" in release
assert "device_trimui_brick" in release and '"knulli_asset_device":"trimui-brick"' in release
assert "trimui-brick" in grab
assert "knulli-a133-trimui-brick-scarab" in doc
print("TrimUI Brick target: ok")
