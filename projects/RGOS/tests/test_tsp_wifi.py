#!/usr/bin/env python3
"""Smart Pro (A133) Wi-Fi: Knulli keeps the XR829 driver (xradio_*_tsp.ko) and its firmware in its root file system,
not in the ramdisk. The build must (1) fetch exactly those files, in Knulli's load order, and (2) pack them into the
RG OS ramdisk, otherwise the launcher says "No Wi-Fi driver loaded"."""
import os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../../.."))
GRAB = os.path.join(ROOT, "tools", "grab_kmods.sh")
fails = 0

def check(ok, msg):
    global fails
    print(("ok   : " if ok else "FAIL : ") + msg); fails += not ok

def read(*p):
    return open(os.path.join(ROOT, *p)).read()

# --- static: CI actually grabs the modules for the Smart Pro ---
wf = read(".github", "workflows", "build-trimui-smart-pro.yml")
check("grab_kmods.sh" in wf and "KMODS_DIR=" in wf, "Smart Pro workflow grabs Knulli's modules and sets KMODS_DIR")
check("knulli-a133-trimui-smart-pro-" in wf, "Smart Pro workflow downloads the A133 Knulli image")
rel = read(".github", "workflows", "release-all-devices.yml")
m = re.search(r'"device":"trimui-smart-pro","[^}]*?"supports_kmods":(true|false)', rel)
check(bool(m) and m.group(1) == "true", "release workflow: Smart Pro has supports_kmods=true")
check('DEVICE="$DEVICE" bash tools/grab_kmods.sh' in rel, "release workflow passes DEVICE to grab_kmods.sh")

# --- static: the grab script knows Knulli's layout ---
g = read("tools", "grab_kmods.sh")
check("xradio_mac_tsp.ko xradio_core_tsp.ko xradio_wlan_tsp.ko" in g, "Smart Pro default module list, in Knulli's S03modules order")
check("hsqs" in g, "root fs squashfs is found by magic (Knulli's is boot/knulli, not batocera)")
check("-e lib/modules" not in g, "no unsquashfs -e <path> (it takes a file list)")

# --- functional: copy_modules / copy_firmware on a Knulli-like tree ---
d = tempfile.mkdtemp()
ver = f"{d}/sq/lib/modules/4.9.191"; fw = f"{d}/fw/lib/firmware"; out = f"{d}/out"
os.makedirs(ver); os.makedirs(fw + "/aic8800d80"); os.makedirs(out)
for n in ["xradio_mac_tsp", "xradio_core_tsp", "xradio_wlan_tsp", "xradio_mac", "xradio_core", "xradio_wlan",
          "pvrsrvkm", "dc_sunxi", "rtlwifi"]:
    open(f"{ver}/{n}.ko", "wb").write(n.encode())
for n in ["boot_xr829.bin", "fw_xr829.bin", "etf_xr829.bin", "fw_xr829_bt.bin", "other.bin"]:
    open(f"{fw}/{n}", "wb").write(n.encode())
open(f"{fw}/aic8800d80/x.bin", "wb").write(b"x")
lines = open(GRAB).read().split("\n")
def idx(pfx): return next(i for i, l in enumerate(lines) if l.startswith(pfx))
pre = lines[idx("# per-device default"):idx('KMODS_KEEP="${KMODS_KEEP')+1]
fns = lines[idx("copy_modules() {"):idx("for part in")]
def run(env, body):
    script = "set -euo pipefail\nout=%s\nUSB_WIFI='' USB_WIFI_KMODS='' USB_WIFI_FW=''\n%s\n%s\n%s\n" % (out, env, "\n".join(pre + fns), body)
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

r = run("DEVICE=trimui-smart-pro", f"copy_modules {ver}; copy_firmware {fw}")
check(r.returncode == 0, f"helpers run ({r.stderr.strip()[:80]})")
check(sorted(os.listdir(out)) == ["firmware", "modules.order", "xradio_core_tsp.ko", "xradio_mac_tsp.ko", "xradio_wlan_tsp.ko"],
      "Smart Pro: only the three _tsp modules are copied (no GPU, no non-tsp xradio, no Realtek)")
check(open(f"{out}/modules.order").read().split() == ["xradio_mac_tsp.ko", "xradio_core_tsp.ko", "xradio_wlan_tsp.ko"],
      "modules.order = mac, core, wlan")
fw_dir = f"{out}/firmware"
check(os.path.isdir(fw_dir), "copy_firmware creates its output directory")
check(sorted(os.listdir(fw_dir)) == ["boot_xr829.bin", "etf_xr829.bin", "fw_xr829.bin"] if os.path.isdir(fw_dir) else False,
      "Smart Pro: only the XR829 firmware")

# --- functional: knulli_tool kmods puts them in the ramdisk tree in that order, firmware in /lib/firmware ---
sys.path.insert(0, os.path.join(ROOT, "tools"))
import knulli_tool as kt
info = dict(kernel=b"K" * 3000, ramdisk=b"R", second=b"", dt=b"D" * 100, kaddr=1, raddr=2, saddr=3, taddr=4,
            page=2048, osver=0, name=bytes(16), extra=bytes(1024))
os.makedirs(f"{d}/k")
open(f"{d}/k/boot.img", "wb").write(kt.build_bootimg(info, b"R", "x"))
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "knulli_tool.py"), "kmods", "--knulli-dir", f"{d}/k",
                    "--output", f"{d}/rd", "--extra-dir", out], capture_output=True, text=True)
check(r.returncode == 0, f"knulli_tool kmods accepts the grabbed dir ({r.stderr.strip()[:80]})")
load = open(f"{d}/rd/lib/modules/modules.load").read().split() if os.path.exists(f"{d}/rd/lib/modules/modules.load") else []
check(load[:3] == ["xradio_mac_tsp.ko", "xradio_core_tsp.ko", "xradio_wlan_tsp.ko"], f"ramdisk load order {load}")
check(os.path.exists(f"{d}/rd/lib/firmware/fw_xr829.bin"), "firmware lands in the ramdisk's /lib/firmware")

# --- launcher: retries the driver load, names the failing stage, writes logs/wifi.log ---
l = read("work", "rgos-frontend", "launcher.c")
check("wifi_load_driver();" in l and "wifi_diag();" in l, "launcher retries the module load and writes diagnostics when there is no interface")
check("SHARE_MNT \"/logs/wifi.log\"" in l and "SYS_delete_module" in l and "rfkill_unblock_wlan" in l, "wifi.log on SHARE; Knulli's reload + rfkill unblock sequence")
check("wifi_get_ipv4()" in l and "SIOCGIFADDR" in l, "DHCP address is read from the kernel interface, not assumed to come from wpa_cli")
check("Wi-Fi connected; no IP from DHCP" in l and "Authentication failed; verify password/security" in l, "DHCP failures are not misreported as incorrect passwords")
check("wifi_associated" in l and "wpa_state=COMPLETED" in l, "WPA association is tracked separately from DHCP")
check("FAILED %s: %s" in read("distributions", "RGOS", "src", "init", "init.c") and "last_err" in read("distributions", "RGOS", "src", "init", "init.c"), "/init's modload.log records why a module failed")
print("all passed" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
