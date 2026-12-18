#!/usr/bin/env python3
"""Static release gate for the Anbernic RG35XX-H KNULLI/Buildroot image artifact."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import struct
import tarfile
import zlib
from pathlib import Path


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def ok(condition: bool, message: str) -> None:
    if not condition:
        fail(message)
    print(f"OK: {message}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_manifest(directory: Path) -> None:
    manifest = (directory / "SHA256SUMS").read_text(encoding="ascii")
    rows = {}
    for line in manifest.splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        rows[name.strip()] = digest.lower()
    expected = {
        "RG OS-anbernic-rg35xx-h.img.gz",
        "RGOS-anbernic-rg35xx-h.tar",
        "boot.img",
    }
    ok(set(rows) == expected, "outer SHA256SUMS lists exactly the expected three files")
    for name, digest in rows.items():
        actual = sha256((directory / name).read_bytes())
        ok(actual == digest, f"SHA-256 matches for {name}")


def parse_gpt(raw: bytes) -> tuple[dict[str, tuple[int, int]], int]:
    sector = 512
    ok(len(raw) % sector == 0, "raw image length is sector-aligned")
    mbr = raw[:sector]
    ok(mbr[510:512] == b"\x55\xaa", "protective MBR signature is present")
    pmbr = None
    for i in range(4):
        entry = mbr[446 + i * 16:446 + (i + 1) * 16]
        if entry[4] == 0xEE:
            pmbr = entry
            break
    ok(pmbr is not None, "protective 0xEE MBR entry is present")
    pmbr_start, pmbr_size = struct.unpack_from("<II", pmbr, 8)
    ok(pmbr_start == 1, "protective MBR starts at LBA 1")

    h = raw[sector:2 * sector]
    ok(h[:8] == b"EFI PART", "primary GPT signature is present")
    hsize = struct.unpack_from("<I", h, 12)[0]
    ok(92 <= hsize <= sector, "primary GPT header size is valid")
    stored_crc = struct.unpack_from("<I", h, 16)[0]
    hc = bytearray(h[:hsize])
    struct.pack_into("<I", hc, 16, 0)
    ok((zlib.crc32(hc) & 0xFFFFFFFF) == stored_crc, "primary GPT header CRC is valid")

    current, alternate, first_usable, last_usable = struct.unpack_from("<QQQQ", h, 24)
    entry_lba, count, entry_size, entry_crc = struct.unpack_from("<QIII", h, 72)
    ok(current == 1, "primary GPT is at LBA 1")
    ok(count == 128 and entry_size == 128, "GPT entry geometry matches the H700 layout")
    start = entry_lba * sector
    length = count * entry_size
    entries = raw[start:start + length]
    ok(len(entries) == length, "complete primary GPT entry array is inside the image prefix")
    ok((zlib.crc32(entries) & 0xFFFFFFFF) == entry_crc, "primary GPT entry-array CRC is valid")
    ok(alternate >= len(raw) // sector, "artifact is the intentional prefix image; backup GPT is beyond the prefix")
    ok(pmbr_size == min(alternate, 0xFFFFFFFF), "protective MBR length matches the original KNULLI GPT extent")
    min_card_sectors = 8_000_000_000 // sector
    ok(alternate < min_card_sectors, "original GPT extent fits on an 8 GB-or-larger target card")

    parts: dict[str, tuple[int, int]] = {}
    for i in range(count):
        e = entries[i * entry_size:(i + 1) * entry_size]
        if not any(e[:16]):
            continue
        name = e[56:128].decode("utf-16le").rstrip("\x00")
        first, last = struct.unpack_from("<QQ", e, 32)
        ok(first <= last, f"partition {name} has ordered boundaries")
        ok(first >= first_usable and last <= last_usable, f"partition {name} is within GPT usable LBAs")
        if name in parts:
            fail(f"duplicate GPT partition name: {name}")
        parts[name] = (first, last)

    expected = {
        "boot": (73728, 114687),
        "env": (114688, 147455),
        "boot-resource": (147456, 10633215),
        "userdata": (10633216, 11681791),
    }
    ok(parts == expected, "GPT partition names and H700 KNULLI boundaries match the reviewed layout")
    ordered = sorted((a, b, name) for name, (a, b) in parts.items())
    for left, right in zip(ordered, ordered[1:]):
        ok(left[1] < right[0], f"partitions {left[2]} and {right[2]} do not overlap")
    return parts, alternate


def verify_boot(boot: bytes, raw: bytes, parts: dict[str, tuple[int, int]]) -> bytes:
    sector = 512
    ok(boot[:8] == b"ANDROID!", "boot.img has Android boot-image magic")
    fields = struct.unpack_from("<8s9II16s512s32s1024s", boot, 0)
    kernel_size, ramdisk_size = fields[1], fields[3]
    page_size, dt_size = fields[8], fields[9]
    ok(page_size == 2048 and page_size & (page_size - 1) == 0, "Android boot page size is valid")
    ok(dt_size == 0, "boot image uses the expected Allwinner DTB-in-boot-package layout")
    end = page_size
    sections = (kernel_size, ramdisk_size, fields[5], dt_size)
    for size in sections:
        end += size
        end = (end + page_size - 1) // page_size * page_size
    ok(end <= len(boot), "boot image sections fit inside boot.img")
    cmdline = fields[12].split(b"\x00")[0]
    ok(b"rdinit=/init" in cmdline and b"console=ttyS0" in cmdline, "boot command line targets the H700 stage-1 init and UART")
    kernel = boot[page_size:page_size + kernel_size]
    versions = re.findall(rb"Linux version ([^\x00\n]{1,180})", kernel)
    ok(bool(versions) and versions[0].startswith(b"4.9.170 "), "embedded kernel identifies as Linux 4.9.170")
    ok(b"squashfs" in kernel, "kernel includes SquashFS support strings")
    boot_start, boot_end = parts["boot"]
    boot_off = boot_start * sector
    ok(len(boot) <= (boot_end - boot_start + 1) * sector, "boot.img fits the raw boot partition")
    ok(raw[boot_off:boot_off + len(boot)] == boot, "boot.img exactly matches bytes embedded in the SD image")
    env_start, env_end = parts["env"]
    env = raw[env_start * sector:(env_end + 1) * sector]
    ok(b"boot_normal=" in env and b"sunxi_flash read" in env, "KNULLI U-Boot environment is present in the env partition")
    return kernel


def verify_tar_and_payload(directory: Path, raw: bytes, parts: dict[str, tuple[int, int]]) -> bytes:
    tar_path = directory / "RGOS-anbernic-rg35xx-h.tar"
    with tarfile.open(tar_path, "r:") as archive:
        members = {m.name: m for m in archive.getmembers() if m.isfile()}
        expected = {"boot.img", "payload.bin", "update.conf", "SHA256SUMS"}
        ok(set(members) == expected, "update TAR contains exactly boot, payload, config and manifest")
        contents = {name: archive.extractfile(name).read() for name in expected}
    sums = {}
    for line in contents["SHA256SUMS"].decode("ascii").splitlines():
        digest, name = line.split(None, 1)
        sums[name.strip()] = digest.lower()
    ok(set(sums) == {"boot.img", "payload.bin", "update.conf"}, "update manifest lists exactly its three payload files")
    for name, digest in sums.items():
        ok(sha256(contents[name]) == digest, f"update TAR SHA-256 matches for {name}")
    boot_file = (directory / "boot.img").read_bytes()
    ok(contents["boot.img"] == boot_file, "update TAR boot.img matches standalone boot.img")
    config = contents["update.conf"].decode("ascii")
    ok('DEVICE="anbernic-rg35xx-h"' in config and 'BOOT_FS="raw"' in config
       and 'PAYLOAD_PART="boot-resource"' in config, "update config targets the RG35XX-H raw boot-resource layout")

    payload = contents["payload.bin"]
    ok(payload[:4] == b"hsqs", "payload is a SquashFS filesystem")
    magic, inodes, _mtime, block_size, _fragments, compression, block_log, _flags, _ids, major, minor = struct.unpack_from(
        "<IIIII6H", payload, 0
    )
    _root_inode, bytes_used = struct.unpack_from("<QQ", payload, 32)
    ok(magic == 0x73717368 and major == 4 and minor == 0, "SquashFS superblock version is 4.0")
    ok(compression == 1 and block_size == 131072 and block_log == 17, "SquashFS uses the expected gzip/128 KiB profile")
    ok(0 < inodes and 0 < bytes_used <= len(payload), "SquashFS byte count and inode count are plausible")
    start = parts["boot-resource"][0] * 512
    end = start + len(payload)
    ok(end <= len(raw), "complete RGOS payload is present in the image prefix")
    ok(raw[start:end] == payload, "payload.bin exactly matches bytes at the boot-resource partition start")
    return payload


def verify_modules(directory: Path, kernel: bytes) -> None:
    module = directory / "8821cs.ko"
    order = directory / "modules.order"
    ok(module.is_file() and module.stat().st_size > 0, "required 8821cs Wi-Fi module is present")
    ok(order.is_file() and "8821cs.ko" in order.read_text(encoding="ascii").splitlines(),
       "8821cs.ko is included in modules.order")
    data = module.read_bytes()
    vermagic = re.search(rb"vermagic=([^\x00]+)", data)
    versions = re.findall(rb"Linux version ([^\x00\n]{1,180})", kernel)
    ok(bool(vermagic) and bool(versions) and b"4.9.170" in vermagic.group(1),
       "8821cs module vermagic matches the embedded 4.9.170 kernel")
    ok((directory / "firmware" / "regulatory.db").is_file()
       and (directory / "firmware" / "regulatory.db.p7s").is_file(),
       "wireless regulatory database and signature are present")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--kmods-dir", type=Path, default=Path("kmods"))
    args = parser.parse_args()
    out = args.out_dir
    verify_manifest(out)
    image_path = out / "RG OS-anbernic-rg35xx-h.img.gz"
    try:
        raw = gzip.decompress(image_path.read_bytes())
    except (OSError, EOFError) as exc:
        fail(f"image gzip stream cannot be decompressed: {exc}")
    ok(len(raw) > 0, "compressed SD image decompresses to a nonempty image")
    parts, _alternate = parse_gpt(raw)
    boot = (out / "boot.img").read_bytes()
    kernel = verify_boot(boot, raw, parts)
    verify_tar_and_payload(out, raw, parts)
    verify_modules(args.kmods_dir, kernel)
    print("PASS: RG35XX-H image, GPT prefix, boot chain, payload and H700 module checks")


if __name__ == "__main__":
    main()
