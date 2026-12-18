#!/usr/bin/env python3
"""Host test: KMODS_DIR modules end up in the ramdisk tree in dependency order, and the compact S layout lets
boot/ramdisk grow when the ramdisk carries modules."""
import gzip, lzma, os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../../.."))
TOOL = os.path.join(ROOT, "tools", "knulli_tool.py")
sys.path.insert(0, os.path.dirname(TOOL))
import knulli_tool as kt
MIB = 1 << 20
fails = 0

def check(ok, msg):
    global fails
    print(("ok   : " if ok else "FAIL : ") + msg); fails += not ok

# H700 module harvesting must avoid Bash parameter-expansion brace parsing in the
# default regex. The real workflow additionally verifies that 8821cs.ko is extracted.
grab_script = open(os.path.join(ROOT, "tools", "grab_kmods.sh")).read()
check('WIFI_RE="${WIFI_RE:-^(8[0-9][0-9][0-9][a-z]?s|' in grab_script and
      'WIFI_RE="${WIFI_RE:-^(8[0-9]{3}' not in grab_script,
      "H700 Wi-Fi module filter uses safe digit classes (not Bash-expanded {3})")

d = tempfile.mkdtemp()
# a Knulli-like module tree: display depends on clk and pwm; one gz, one xz
md = f"{d}/lib/modules/5.15.0/kernel/drivers"
os.makedirs(f"{md}/gpu"); os.makedirs(f"{md}/clk")
open(f"{md}/gpu/sunxi-drm.ko", "wb").write(b"DRM")
open(f"{md}/clk/sunxi-clk.ko.gz", "wb").write(gzip.compress(b"CLK"))
open(f"{md}/gpu/sunxi-pwm.ko.xz", "wb").write(lzma.compress(b"PWM"))
open(f"{d}/lib/modules/5.15.0/modules.dep", "w").write(
    "kernel/drivers/gpu/sunxi-drm.ko: kernel/drivers/clk/sunxi-clk.ko.gz kernel/drivers/gpu/sunxi-pwm.ko.xz\n"
    "kernel/drivers/clk/sunxi-clk.ko.gz:\nkernel/drivers/gpu/sunxi-pwm.ko.xz: kernel/drivers/clk/sunxi-clk.ko.gz\n")

# a Knulli dir with a boot.img (no modules in its ramdisk) so `kmods` has something to open
info = dict(kernel=b"K" * 3000, ramdisk=b"R", second=b"", dt=b"D" * 100, kaddr=1, raddr=2, saddr=3, taddr=4,
            page=2048, osver=0, name=bytes(16), extra=bytes(1024))
os.makedirs(f"{d}/k")
open(f"{d}/k/boot.img", "wb").write(kt.build_bootimg(info, b"R", "x"))
r = subprocess.run([sys.executable, TOOL, "kmods", "--knulli-dir", f"{d}/k", "--output", f"{d}/o",
                    "--extra-dir", f"{d}/lib/modules"], capture_output=True, text=True)
check(r.returncode == 0, f"kmods --extra-dir runs ({r.stderr.strip()[:80]})")
dest = f"{d}/o/lib/modules"
check(sorted(os.listdir(dest)) == ["modules.load", "sunxi-clk.ko", "sunxi-drm.ko", "sunxi-pwm.ko"], "modules decompressed and flattened")
check(open(f"{dest}/sunxi-clk.ko", "rb").read() == b"CLK" and open(f"{dest}/sunxi-pwm.ko", "rb").read() == b"PWM", "gz/xz contents intact")
check(open(f"{dest}/modules.load").read().split() == ["sunxi-clk.ko", "sunxi-pwm.ko", "sunxi-drm.ko"], "load order follows modules.dep")

# Wi-Fi firmware next to the modules ends up in the ramdisk's /lib/firmware
os.makedirs(f"{d}/lib/modules/firmware/rtw88")
open(f"{d}/lib/modules/firmware/rtw88/rtw8821c_fw.bin", "wb").write(b"FW")
r = subprocess.run([sys.executable, TOOL, "kmods", "--knulli-dir", f"{d}/k", "--output", f"{d}/o3",
                    "--extra-dir", f"{d}/lib/modules"], capture_output=True, text=True)
check(r.returncode == 0 and open(f"{d}/o3/lib/firmware/rtw88/rtw8821c_fw.bin", "rb").read() == b"FW", "firmware copied to lib/firmware")

# without any modules the build warns loudly
r = subprocess.run([sys.executable, TOOL, "kmods", "--knulli-dir", f"{d}/k", "--output", f"{d}/o2"], capture_output=True, text=True)
check(r.returncode == 0 and "NO kernel modules" in r.stderr, "no modules: loud warning on stderr")

# compact layout: Knulli's boot (25 MiB) and ramdisk (4 MiB) are smaller than what a module-laden ramdisk needs
S = [("boot-resource", 36 * MIB, 5120 * MIB), ("env", 5156 * MIB, 16 * MIB), ("boot", 5172 * MIB, 25 * MIB),
     ("ramdisk", 5197 * MIB, 4 * MIB), ("userdata", 5201 * MIB, 512 * MIB)]
head = bytearray(36 * MIB)
head[510:512] = b"\x55\xaa"; head[512:520] = b"EFI PART"
struct.pack_into("<QII", head, 512 + 72, 2, 128, 128)
for i, (n, s, z) in enumerate(S):
    e = bytearray(128); e[0:16] = bytes([1] * 16)
    struct.pack_into("<QQ", e, 32, s // 512, (s + z) // 512 - 1)
    e[56:56 + 2 * len(n)] = n.encode("utf-16-le")
    head[1024 + 128 * i:1024 + 128 * (i + 1)] = e
head += bytes(0)
_, placed, total, _ = kt.compact_gpt(bytes(head), {}, 30 * MIB, 40 * MIB, 16 * MIB, 16 * MIB)
check(placed["ramdisk"][1] >= 41 * MIB and placed["boot"][1] >= 31 * MIB, "ramdisk and boot partitions grow for a 40 MiB ramdisk")
check(placed["env"][1] == 16 * MIB, "env keeps its size")
offs = sorted(placed.values()); check(all(a[0] + a[1] <= b[0] for a, b in zip(offs, offs[1:])), "partitions do not overlap")
print("all passed" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
