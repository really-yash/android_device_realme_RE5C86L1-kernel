#!/usr/bin/env python3
"""Validate and stage private RE5C86L1 .940 kernel inputs from a single image set."""

import argparse
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
BOOT = "d6b36c47a4d780f126c8f15354ccdba20b13d64a408a02eca73fbea6ddf393bc"
VENDOR_BOOT = "d8cae282d4425621f29b6d3c0d132db17d7bc675ad9e6f1f1e4a7349ef830c9d"
# Compare the entire DTBO, including the OEM trailer, normalized to partition size.
DTBO_PADDED = {
    "RMX3869": "34d7a19c439070fc053ed65af6ca99f68b4cd918c7eb09e95054a917e2ba6646",
    "RMX3870": "2fed4e7b14cb9388d3ecefaa8be8f836a2ccbefa2b498c3232a84ec491c4a144",
}
DTB = "6143775c158f020bdcfe7b763c471c7d9ec446cc5bc34c827b3d21456e2444d8"
PLATFORM = "ebb1b415436d3a271cb682afe577849e0d2a96323e4b0d3f987a632d6d7fa1f4"
CPIO = "4ab9843916fd6e6ef9ef12039b679b4b01419c9ccdf419f08b52bb514e374f2d"
MIB = 1 << 20


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(blob, expected, name):
    require(sha256(blob).hexdigest() == expected, f"{name} does not match stock .940")


def align(value):
    return (value + 4095) & ~4095


def split_vendor_boot(image):
    magic, version, page = unpack_from("<8sII", image)
    require((magic, version, page) == (b"VNDRBOOT", 4, 4096), "vendor_boot header")
    ramdisk_size = unpack_from("<I", image, 24)[0]
    header_size, dtb_size, _, table_size, count, entry_size, config_size = unpack_from(
        "<IIQ4I", image, 2096)
    require((header_size, table_size, count, entry_size, config_size) ==
            (2128, 216, 2, 108, 0), "vendor_boot layout")
    dtb_at = page + align(ramdisk_size)
    table = dtb_at + align(dtb_size)
    dtb = image[dtb_at:dtb_at + dtb_size]
    length, offset, kind = unpack_from("<III", image, table)
    require((offset, kind) == (0, 1), "expected platform ramdisk first")
    recovery, offset, kind, name = unpack_from("<III32s", image, table + entry_size)
    require((offset, kind, name.rstrip(b'\0')) == (length, 2, b"recovery")
            and length + recovery == ramdisk_size, "expected named recovery fragment")
    platform = image[page:page + length]
    digest(dtb, DTB, "mt6877.dtb")
    digest(platform, PLATFORM, "platform.cpio.lz4")
    return dtb, platform


def platform_files(archive):
    """Parse only the regular files expected in the .940 newc archive."""
    directories = {"first_stage_ramdisk", "lib", "lib/modules"}
    required = {"first_stage_ramdisk/fstab.mt6877"}
    required.update("lib/modules/modules." + suffix for suffix in
                    ("alias", "dep", "load", "load.recovery", "softdep"))
    files = {}
    pos = 0
    while True:
        header = archive[pos:pos + 110]
        require(len(header) == 110 and header[:6] == b"070701", "invalid newc header")
        fields = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        mode, links, size, n = fields[1], fields[4], fields[6], fields[11]
        pos += 110
        raw = archive[pos:pos + n]
        require(0 < n <= 256 and len(raw) == n and raw[-1] == 0, "invalid newc name")
        name = raw[:-1].decode("ascii")
        start = (pos + n + 3) & ~3
        pos = (start + size + 3) & ~3
        require(links == 1 and size >= 0 and pos <= len(archive), "invalid newc entry")
        if name == "TRAILER!!!":
            require(size == 0 and not any(archive[pos:]), "invalid newc trailer")
            break
        if name in directories:
            require(mode == 0o40755 and size == 0, "unexpected newc directory")
            directories.remove(name)
            continue
        require(mode == 0o100644 and name not in files and
                (name in required or re.fullmatch(r"lib/modules/[A-Za-z0-9_+.-]+\.ko", name)),
                f"unexpected newc path or mode {name!r}")
        files[name] = memoryview(archive)[start:start + size]
    require(not directories and required <= files.keys() and len(files) == 233,
            "incomplete platform ramdisk")
    return {"platform/" + name: data for name, data in files.items()}


def collect(images, model):
    for name, size in (("boot.img", 40), ("vendor_boot.img", 64)):
        require((images / name).stat().st_size == size * MIB, f"unexpected {name} size")
    dtbo_path = images / "dtbo.img"
    require(2360528 <= dtbo_path.stat().st_size <= 8 * MIB, "unexpected dtbo.img size")
    dtbo = dtbo_path.read_bytes()
    digest(dtbo.ljust(8 * MIB, b"\0"), DTBO_PADDED[model], f"{model} dtbo.img")
    boot = (images / "boot.img").read_bytes()
    digest(boot, BOOT, "boot.img")
    require(boot[:8] == b"ANDROID!" and unpack_from("<I", boot, 40)[0] == 4
            and unpack_from("<II", boot, 8) == (14939091, 0), "boot v4 kernel layout")
    vendor_boot = (images / "vendor_boot.img").read_bytes()
    digest(vendor_boot, VENDOR_BOOT, "vendor_boot.img")
    dtb, platform = split_vendor_boot(vendor_boot)
    del vendor_boot
    cpio = subprocess.run(["lz4", "-dc"], input=platform, stdout=subprocess.PIPE,
                          check=True).stdout
    digest(cpio, CPIO, "decompressed platform ramdisk")
    return {"boot.img": boot, "dtbo.img": dtbo, "mt6877.dtb": dtb,
            "platform.cpio.lz4": platform, **platform_files(cpio)}


def stage(model, files):
    dest = ROOT / model
    require(not dest.is_symlink(), f"refusing symlink {dest}")
    if dest.exists():
        entries = list(dest.rglob("*"))
        require(dest.is_dir() and not any(p.is_symlink() for p in entries)
                and {str(p.relative_to(dest)) for p in entries if not p.is_dir()} == set(files)
                and all((dest / n).is_file() and (dest / n).read_bytes() == data
                        for n, data in files.items()),
                f"{dest} already exists with different content. Move it aside first.")
        return
    with TemporaryDirectory(prefix=".import-", dir=ROOT) as tmp:
        for name, data in files.items():
            output = Path(tmp) / name
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(data)
        Path(tmp).rename(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=sorted(DTBO_PADDED), required=True)
    parser.add_argument("--images", type=Path, required=True,
                        help="Directory containing boot.img, vendor_boot.img and dtbo.img")
    args = parser.parse_args()
    try:
        files = collect(args.images, args.model)
        stage(args.model, files)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    print(f"{args.model} .940 stock kernel inputs verified in {ROOT / args.model}")


if __name__ == "__main__":
    main()
