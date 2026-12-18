# RG35XX-H ArkOS-inspired port: engineering status

**Branch:** `rg35xxh-arkos-port-lab`  
**Target:** Anbernic RG35XX-H (Allwinner H700 / sun50iw9p1, ARM64, 640x480)  
**Status:** pre-build engineering audit; no image has been built or hardware-validated by this branch.

## Objective

Develop an ArkOS-inspired user experience for the RG35XX-H without transplanting an incompatible Rockchip kernel. The H700 boot chain, kernel, device tree and matching kernel modules must remain a matched device-specific set. ArkOS/dArkOS is a source of userland ideas and components only after ABI, dependency, licensing and runtime checks.

## Confirmed baseline in upstream RG OS

- The RG35XX-H target is selected as `DEVICE=anbernic-rg35xx-h`.
- Its device profile uses Linux evdev input, native landscape framebuffer geometry, and does not drive the TrimUI UART pad MCU or guessed power GPIOs.
- The RetroArch profile defines the RG35XX-H Nintendo-labelled face-button layout.
- The build workflow uses Ubuntu 24.04, Buildroot, and a KNULLI H700 release asset; it has a six-hour job timeout.
- The workflow defaults to raw boot image layout, KNULLI tag `20260511`, codename `scarab`, Buildroot `2025.02`, and attempts to collect KNULLI kernel modules.
- The KNULLI module-collection step is marked `continue-on-error: true`; a successful image build therefore does not prove all optional device modules were collected.
- Upstream documentation explicitly says the RG35XX-H integration has not been boot-tested on physical hardware.

## Local evidence already collected (KNULLI August 2025 image)

The earlier static analysis of the user's local KNULLI image found:
- Allwinner H700 family device tree compatible strings (`allwinner,h616`, `arm,sun50iw9p1`), model Anbernic RG35XX-H.
- Linux 4.9.170 ARM64 kernel, 640x480 panel profile, DISP2 display stack, and evdev/gpio-keys-polled input.
- A device-specific boot package containing U-Boot, monitor, `p1.dtbo`, and `sunxi.fex`.
- Kernel configuration and module inventory that must not be mixed with the ArkOS RK3326 kernel or modules.

This local August 2025 image is **not** assumed interchangeable with the workflow's May 2026 KNULLI asset. Boot package, environment, partition layout, kernel and modules must be treated as a single release-matched set.

## Hard safety constraints

1. Never write to the user's original MUOS card.
2. Never write to the handheld's internal storage, bootloader, SPI/NAND, or device partitions.
3. Do not run destructive image-writing commands in CI or local scripts.
4. Build artifacts are for inspection only until all static checks pass.
5. Physical validation, if eventually approved, must use a separate expendable microSD and a documented recovery path.
6. Never claim bootability from a successful CI build alone.

## Engineering work packages

### A. Reproducible baseline
- Pin the RG OS source commit, KNULLI release tag/codename, Buildroot version and external source revisions.
- Record SHA-256 for every downloaded base image, kernel, DTB, boot package and final artifact.
- Confirm that the chosen KNULLI release asset and its partition layout match the extraction logic in `tools/knulli_tool.py`.

### B. Hardware integrity
- Keep H700 U-Boot, environment, boot image, DTB/DTBO and kernel modules from the same KNULLI release.
- Verify the target's RAM variant before any future physical test; never infer DDR3/DDR4 from the model name.
- Verify panel DTB selection, framebuffer geometry, evdev device identity, all buttons/axes, audio, battery/charging, suspend/resume, Wi-Fi, Bluetooth and HDMI separately.

### C. ArkOS component assessment
For each candidate component, record source revision, license, architecture, libc/ABI, dependencies, required kernel interfaces, storage paths, input assumptions and test evidence. Reject RK3326 kernel/DTB/board-specific modules. Do not copy an entire ArkOS root filesystem wholesale.

### D. Product scope
The first milestone is a reproducible, statically validated H700 image with the existing RG OS launcher and emulator baseline. Only after that baseline is independently verified should we add an ArkOS-inspired frontend/theme/configuration layer or optional services such as PortMaster. PortMaster is not assumed present merely because it existed in a prior RG OS revision or another distribution.

### E. Release gates
- **Gate 1 — Source audit:** pinned sources and documented diffs.
- **Gate 2 — Build:** CI build completes and artifact hashes are recorded.
- **Gate 3 — Static image validation:** partition table, boot chain, kernel/DTB identity, module vermagic/dependencies, root filesystem, init path and payload boundaries verified.
- **Gate 4 — Functional test plan:** per-device test matrix and recovery procedure prepared.
- **Gate 5 — Physical test:** only on a separate microSD, after explicit user approval; original MUOS card remains untouched.

## Immediate blockers

- The user's exact RAM variant has not been confirmed.
- The local KNULLI August 2025 image differs from the CI workflow's default May 2026 KNULLI asset.
- The U-Boot overlay application path for `p1.dtbo` has not yet been conclusively established.
- The RG35XX-H upstream target is documented as unvalidated on physical hardware.
- ArkOS components have not yet undergone per-component ABI, dependency and license review.

## Current decision

Use upstream RG OS as the H700 boot and Buildroot foundation. Do not replace its kernel or boot chain with RG351P/RK3326 ArkOS components. Treat the ArkOS-inspired layer as a separate, incremental userland project with tests and explicit release gates.
