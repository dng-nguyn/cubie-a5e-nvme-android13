#!/usr/bin/env python3
"""Offline unit tests for nvme_slot_a_writer.py safety checks."""
import pathlib
import struct
import tempfile

from nvme_slot_a_writer import (
    EXPECTED_DEVICE,
    EXPECTED_NVME_DISK,
    EXPECTED_NVME_SIZE,
    FORBIDDEN_PARTS,
    NVME_ALLOWLIST,
    assert_write_allowed,
    inspect_misc_bcb,
    inspect_vbmeta_header,
    verify_nvme_slot_a_targets,
)


def make_fake_images(tmp: pathlib.Path, oversized_part=None, small_part=None):
    images = {}
    for part, (_idx, size) in NVME_ALLOWLIST.items():
        if part == oversized_part:
            data = b"\xAA" * (size + 1)
        elif part == small_part:
            data = b"short-" + part.encode()
        else:
            data = (f"fake-{part}").encode()
        p = tmp / f"{part}.img"
        p.write_bytes(data)
        images[part] = p
    return images


def make_valid_reader(boot_devices="5600000.pcie", overrides=None):
    overrides = overrides or {}
    responses = {
        "getprop ro.product.device": EXPECTED_DEVICE,
        "su 0 id -u": "0",
        "getprop ro.boot.boot_devices": boot_devices,
        f"su 0 test -b {EXPECTED_NVME_DISK} && echo OK": "OK",
        "su 0 cat /sys/block/nvme0n1/device/model": "SAMSUNG MZ9L4128HBLB-00BMV",
        f"su 0 blockdev --getsize64 {EXPECTED_NVME_DISK}": str(EXPECTED_NVME_SIZE),
    }
    for part, (idx, size) in NVME_ALLOWLIST.items():
        node = f"nvme0n1p{idx}"
        path = f"/dev/block/{node}"
        if "pcie" in boot_devices:
            responses[f"su 0 readlink -f /dev/block/by-name/{part}"] = path
        else:
            # In sdmmc recovery mode, by-name points to mmcblk0p*, NOT nvme0n1p*.
            # The writer must NEVER read by-name in sdmmc mode.
            responses[f"su 0 readlink -f /dev/block/by-name/{part}"] = f"/dev/block/mmcblk0p{idx}"
        responses[f"su 0 blockdev --getsize64 {path}"] = str(size)
        responses[f"su 0 cat /sys/class/block/{node}/uevent"] = (
            f"MAJOR=259\nMINOR={idx}\nDEVNAME={node}\nDEVTYPE=partition\nPARTN={idx}\nPARTNAME={part}\n"
        )
    responses.update(overrides)

    def read_fn(cmd):
        if cmd not in responses:
            raise AssertionError(f"Unexpected command: {cmd!r}")
        if "sdmmc" in boot_devices and "by-name" in cmd:
            raise AssertionError(f"MUST NOT resolve by-name in sdmmc mode: {cmd!r}")
        return responses[cmd]

    return read_fn


def expect_reject(label, fn):
    try:
        fn()
    except SystemExit as e:
        print(f"PASS reject [{label}]: {e}")
        return
    raise AssertionError(f"FAIL [{label}]: expected SystemExit, got pass")


def main():
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        images = make_fake_images(tmp)

        # 1. Valid PCIe/NVMe boot mode
        mode, verified = verify_nvme_slot_a_targets(make_valid_reader("5600000.pcie"), images, printer=None)
        assert mode == "pcie"
        assert len(verified) == len(NVME_ALLOWLIST)
        assert verified["env_a"]["path"] == "/dev/block/nvme0n1p3"
        assert verified["vbmeta_a"]["path"] == "/dev/block/nvme0n1p13"
        print("PASS accept [valid pcie/NVMe boot mode]")

        # 2. Valid microSD recovery boot mode (does NOT touch by-name/mmcblk0)
        mode_sd, verified_sd = verify_nvme_slot_a_targets(
            make_valid_reader("4020000.sdmmc"), images, printer=None
        )
        assert mode_sd == "sdmmc"
        assert verified_sd["boot_a"]["path"] == "/dev/block/nvme0n1p5"
        print("PASS accept [valid sdmmc recovery mode ignoring by-name]")

        # 3. Wrong PARTNAME in uevent
        bad_partname = make_valid_reader(
            "4020000.sdmmc",
            {
                "su 0 cat /sys/class/block/nvme0n1p5/uevent": "DEVTYPE=partition\nPARTNAME=boot_b\n",
            },
        )
        expect_reject("wrong PARTNAME", lambda: verify_nvme_slot_a_targets(bad_partname, images, printer=None))

        # 4. Wrong DEVTYPE in uevent
        bad_devtype = make_valid_reader(
            "4020000.sdmmc",
            {
                "su 0 cat /sys/class/block/nvme0n1p5/uevent": "DEVTYPE=disk\nPARTNAME=boot_a\n",
            },
        )
        expect_reject("wrong DEVTYPE", lambda: verify_nvme_slot_a_targets(bad_devtype, images, printer=None))

        # 5. Wrong partition size
        bad_part_size = make_valid_reader(
            "5600000.pcie",
            {
                "su 0 blockdev --getsize64 /dev/block/nvme0n1p7": "999999",
            },
        )
        expect_reject("wrong partition size", lambda: verify_nvme_slot_a_targets(bad_part_size, images, printer=None))

        # 6. Wrong disk size
        bad_disk_size = make_valid_reader(
            "5600000.pcie",
            {
                f"su 0 blockdev --getsize64 {EXPECTED_NVME_DISK}": "128035675648",
            },
        )
        expect_reject("wrong disk size", lambda: verify_nvme_slot_a_targets(bad_disk_size, images, printer=None))

        # 7. Wrong NVMe model
        bad_model = make_valid_reader(
            "5600000.pcie",
            {
                "su 0 cat /sys/block/nvme0n1/device/model": "UNKNOWN-DISK-1234",
            },
        )
        expect_reject("wrong nvme model", lambda: verify_nvme_slot_a_targets(bad_model, images, printer=None))

        # 8. Forbidden partitions rejected via verify_nvme_slot_a_targets & assert_write_allowed
        for fpart in ("super", "metadata", "media_data", "userdata", "misc"):
            assert fpart in FORBIDDEN_PARTS
            expect_reject(
                f"forbidden partition {fpart}",
                lambda p=fpart: verify_nvme_slot_a_targets(
                    make_valid_reader("5600000.pcie"), {p: images["env_a"]}, printer=None
                ),
            )
            expect_reject(
                f"assert_write_allowed {fpart}",
                lambda p=fpart: assert_write_allowed(p, "/dev/block/nvme0n1p11"),
            )

        # 9. mmcblk* device path rejected unconditionally
        expect_reject("mmcblk device path", lambda: assert_write_allowed("env_a", "/dev/block/mmcblk0p3"))

        # 10. Wrong by-name symlink in pcie mode (pointing to mmcblk0p3)
        bad_pcie_link = make_valid_reader(
            "5600000.pcie",
            {
                "su 0 readlink -f /dev/block/by-name/env_a": "/dev/block/mmcblk0p3",
            },
        )
        expect_reject("pcie mode by-name pointing to mmcblk0", lambda: verify_nvme_slot_a_targets(bad_pcie_link, images, printer=None))

        # 11. Wrong device property and non-root uid
        expect_reject(
            "wrong device prop",
            lambda: verify_nvme_slot_a_targets(
                make_valid_reader("5600000.pcie", {"getprop ro.product.device": "other-board"}),
                images,
                printer=None,
            ),
        )
        expect_reject(
            "non-root uid",
            lambda: verify_nvme_slot_a_targets(
                make_valid_reader("5600000.pcie", {"su 0 id -u": "2000"}),
                images,
                printer=None,
            ),
        )

        # 12. Ambiguous boot_devices
        expect_reject(
            "ambiguous boot_devices",
            lambda: verify_nvme_slot_a_targets(
                make_valid_reader("4020000.sdmmc 5600000.pcie"),
                images,
                printer=None,
            ),
        )

    # 13. Oversized local image
    with tempfile.TemporaryDirectory() as td2:
        tmp2 = pathlib.Path(td2)
        bad_imgs = make_fake_images(tmp2, oversized_part="vbmeta_a")
        expect_reject(
            "oversized local image",
            lambda: verify_nvme_slot_a_targets(make_valid_reader("4020000.sdmmc"), bad_imgs, printer=None),
        )

    # 14. Read-only helpers smoke check on minimal synthetic headers
    fake_misc = b"boot-recovery\x00" + b"\x00" * (4096 - 14)
    bcb = inspect_misc_bcb(fake_misc)
    assert not bcb["all_zero"] and bcb["command"] == "boot-recovery"
    hdr = bytearray(256)
    hdr[0:4] = b"AVB0"
    struct.pack_into(">II", hdr, 4, 1, 0)
    struct.pack_into(">I", hdr, 28, 0)  # NONE
    struct.pack_into(">I", hdr, 120, 0)  # flags=0
    vb = inspect_vbmeta_header(bytes(hdr))
    assert vb["algorithm"] == "NONE" and vb["flags"] == 0
    print("PASS accept [inspect_misc_bcb and inspect_vbmeta_header]")

    print("ALL NVME SLOT-A WRITER UNIT TESTS PASSED")


if __name__ == "__main__":
    main()
