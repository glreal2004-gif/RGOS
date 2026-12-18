#!/usr/bin/env python3
"""Cores come from the buildbot at build time and are preinstalled on first launch; the launcher has no core installer."""
import pathlib, re, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[3]
bad = 0
def check(ok, what):
    global bad
    print(("ok  : " if ok else "FAIL: ") + what)
    bad += not ok
check(not (ROOT / "packages/emulators").exists(), "no emulator packages")
for f in ["config/buildroot/rgos_defconfig", "config/buildroot/rgos_tsps_defconfig"]:
    t = (ROOT / f).read_text()
    check(not re.search(r"BR2_PACKAGE_RGOS_(?!INIT|STAGE1|LAUNCHER|RETROARCH)\w+=y", t), f + " builds no cores from source")
build = (ROOT / "scripts/build.sh").read_text()
check("emulators" not in build and "libretro.git" not in build, "build.sh builds no cores from source")
check("stage_cores" in build and "buildbot.libretro.com" in build and "cores-pre" in build, "build.sh downloads the buildbot cores into the payload")
core_stage = build.split("stage_cores() {", 1)[1].split("\nbuild_ramdisk()", 1)[0]
check("required core" in core_stage and "core staging incomplete" in core_stage and
      'die "the RG OS partition image is $sz B but only $ROOTFS_MAX B fit the partition' in build,
      "build fails on missing cores and rejects an oversized payload instead of silently skipping cores")
launcher0 = (ROOT / "work/rgos-frontend/launcher.c").read_text()
check("cores_preinstall" in launcher0 and "/cores-pre/" in launcher0 and ".preinstalled" in launcher0, "launcher preinstalls the payload's cores once")
launcher = (ROOT / "work/rgos-frontend/launcher.c").read_text()
check(not re.search(r'"/lib/[^"]*_libretro\.so', launcher), "launcher does not look for cores in /lib")
check('"MAME", "mame", "mame2003_plus_libretro.so"' in launcher and
      '"MAME / MAME 2003-Plus"' in launcher,
      "MAME uses the compact buildbot core instead of the 112 MB current MAME package")
check('"PICO-8", "pico8", "retro8_libretro.so"' in launcher and
      '"retro8_libretro.so", "Retro8 (PICO-8)"' in launcher and
      "fake08_libretro.so" not in launcher,
      "PICO-8 uses the available Retro8 buildbot package instead of the missing FAKE-08 package")
systems_block = launcher.split("static const struct sysdef SYSTEMS[] = {", 1)[1].split("};", 1)[0]
cores_block = launcher.split("static const struct coredef CORES[] = {", 1)[1].split("};", 1)[0]
system_cores = set(re.findall(r'"([a-z0-9_]+_libretro\.so)"', systems_block))
listed_cores = set(re.findall(r'"([a-z0-9_]+_libretro\.so)"', cores_block))
check(system_cores <= listed_cores, "every system's selected core is included in the preinstall list")
for f in ["config/buildroot/rgos_defconfig", "config/buildroot/rgos_tsps_defconfig"]:
    t = (ROOT / f).read_text()
    check(all(k in t for k in ["WPA_SUPPLICANT=y", "DHCPCD=y", "LIBCURL_CURL=y", "CA_CERTIFICATES=y", "UNZIP=y"]), f + " has the Wi-Fi tools")
check("Connectivity" in launcher and "SC_CONN" in launcher, "Settings has a Connectivity group")
check("HB_CORES" not in launcher and "SC_CORES" not in launcher and "core_download" not in launcher, "no Core Installer screen")
with tempfile.TemporaryDirectory() as t:
    exe = t + "/self"
    frontend = (ROOT / "work/rgos-frontend/launcher.c").resolve()
    wrapper = pathlib.Path(t) / "launcher_selftest.c"
    # The Wi-Fi self-test writes into a temporary directory, so explicitly mark
    # SHARE as available in this host-only harness (no device mount is involved).
    wrapper.write_text(
        '#define main rgos_launcher_main\n'
        f'#include "{frontend.as_posix()}"\n'
        '#undef main\n'
        'int main(int argc, char **argv) { share_mounted = 1; return rgos_launcher_main(argc, argv); }\n'
    )
    subprocess.run(["gcc", "-w", "-DRGOS_SELFTEST", "-I" + str(ROOT / "distributions/RGOS/src/common"),
                    "-o", exe, str(wrapper), "-lm"], check=True)
    r = subprocess.run([exe, "cores", t + "/share"], capture_output=True, text=True)
    check(r.returncode == 0 and "FAIL" not in r.stdout, "core table self-test")
    r = subprocess.run([exe, "wifi", t + "/wifi"], capture_output=True, text=True)
    if r.returncode != 0 or "FAIL" in r.stdout:
        print(r.stdout)
    check(r.returncode == 0 and "FAIL" not in r.stdout, "Wi-Fi self-test")
sys.exit(1 if bad else 0)
