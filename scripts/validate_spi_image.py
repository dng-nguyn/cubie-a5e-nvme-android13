#!/usr/bin/env python3
"""Validate a 16 MiB Allwinner SPI NOR image used by the Cubie A5E.

Checks, using the vendor structures in research/src/aw-u-boot-2018:

  * file size (default exactly 16 MiB),
  * boot0 eGON.BT0 magic, length (<= 63,488 bytes) and word-sum checksum,
  * TOC1 boot_package magic/end magic, add_sum, valid_len <= 966,656,
    item table/alignment/range/overlap,
  * MBR + GPT at CONFIG_SPINOR_LOGICAL_OFFSET (default 2016 sectors = 0xFC000),
    header and entry CRCs, usable ranges and flash bounds,
  * U-Boot environment CRC32 (normally the GPT "env" partition),
  * occupied/free ranges and overlaps.

This is read-only.  It never opens a block device for writing.

Example::

    python scripts/validate_spi_image.py \
        C:\\Users\\Admin\\Downloads\\cubie_a5e_spi_nor_raw_050624.img \
        --json logs/validate-spi-reference.json \
        --report logs/validate-spi-reference.txt
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
import time
import zlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import image_common as ic  # noqa: E402

VERSION = "1.0"
SCRIPT = "validate_spi_image.py"
MiB = 1024 * 1024
KiB = 1024

BOOT0_MAGIC = b"eGON.BT0"
BOOT0_MAX_LEN = 63488                 # 0xF800
BOOT0_STAMP = 0x5F0A6C39
TOC1_OFFSET = 0x10000
TOC1_MAGIC = 0x89119800
TOC1_END_MAGIC = 0x3B45494D
TOC1_HEADER_SIZE = 0x40
TOC1_ITEM_SIZE = 0x170
TOC1_ITEM_END_MAGIC = 0x3B454949
TOC1_MAX_VALID_LEN = 966656           # 0xEC000
TOC1_ITEM_ALIGN = 0x400
SPI_SIZE = 16 * MiB
SPINOR_LOGICAL_OFFSET_SECTORS = 2016  # 0xFC000


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def jsonable(obj: Any) -> Any:
    """Recursively convert bytes (GPT signatures, etc.) for JSON output."""
    if isinstance(obj, bytes):
        return obj.hex()
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return obj


def parse_num(text: str) -> int:
    s = str(text).strip()
    if s.lower().startswith("0x"):
        return int(s, 16)
    return int(s, 0)


def parse_size(text: str) -> int:
    return ic.parse_size(text, default_unit="byte")


def u32_sum(data: bytes, checksum_offset: int) -> int:
    if len(data) % 4:
        raise ValueError("checksum range is not 4-byte aligned")
    buf = bytearray(data)
    struct.pack_into("<I", buf, checksum_offset, BOOT0_STAMP)
    return sum(struct.unpack("<%dI" % (len(buf) // 4), buf)) & 0xFFFFFFFF


def validate_boot0(data: bytes, report: ic.Report) -> Dict[str, Any]:
    info: Dict[str, Any] = {}
    report.section("boot0")
    if len(data) < 0x40:
        report.check("boot0 header present", False, "file shorter than 0x40")
        return info
    jump = struct.unpack_from("<I", data, 0)[0]
    magic = data[4:12]
    stored = struct.unpack_from("<I", data, 0x0C)[0]
    length = struct.unpack_from("<I", data, 0x10)[0]
    pub_head_size = struct.unpack_from("<I", data, 0x14)[0]
    ret_addr = struct.unpack_from("<I", data, 0x1C)[0]
    run_addr = struct.unpack_from("<I", data, 0x20)[0]
    info.update({"jump": jump, "magic": magic.decode("ascii", "replace"),
                 "stored_checksum": stored, "length": length,
                 "pub_head_size": pub_head_size, "ret_addr": ret_addr,
                 "run_addr": run_addr})
    report.info("magic=%r jump=%#x stored_checksum=%#x length=%#x (%d)"
                % (magic, jump, stored, length, length))
    report.info("pub_head_size=%#x ret_addr=%#x run_addr=%#x"
                % (pub_head_size, ret_addr, run_addr))

    report.check("boot0 magic", magic == BOOT0_MAGIC, repr(magic))
    report.check("boot0 length non-zero", length > 0, "%d" % length)
    report.check("boot0 length <= 63,488", 0 < length <= BOOT0_MAX_LEN,
                 "%d (limit %d)" % (length, BOOT0_MAX_LEN))
    report.check("boot0 length 4-byte aligned", length % 4 == 0, str(length))
    report.check("boot0 length within file", 0 < length <= len(data),
                 "%d <= %d" % (length, len(data)))
    report.check("boot0 does not overlap TOC1",
                 0 < length <= TOC1_OFFSET, "end=%#x TOC1=%#x" %
                 (length, TOC1_OFFSET))
    if 0 < length <= len(data) and length % 4 == 0:
        calc = u32_sum(data[:length], 0x0C)
        info["calculated_checksum"] = calc
        report.check("boot0 checksum", calc == stored,
                     "stored=%#x calculated=%#x" % (stored, calc))
    return info


def validate_toc1(data: bytes, offset: int, report: ic.Report) -> Tuple[Dict[str, Any], List[Tuple[int, int, str]]]:
    info: Dict[str, Any] = {"offset": offset, "items": []}
    ranges: List[Tuple[int, int, str]] = []
    report.section("TOC1 boot_package")
    if offset + TOC1_HEADER_SIZE > len(data):
        report.check("TOC1 header present", False, "offset %#x outside file" % offset)
        return info, ranges
    head = data[offset:offset + TOC1_HEADER_SIZE]
    name = head[0:16].split(b"\x00")[0].decode("ascii", "replace")
    fields = struct.unpack_from("<12I", head, 16)
    (magic, add_sum, serial, status, items_nr, valid_len,
     version_main, version_sub, r0, r1, r2, end) = fields
    info.update({"name": name, "magic": magic, "add_sum": add_sum,
                 "serial_num": serial, "status": status, "items_nr": items_nr,
                 "valid_len": valid_len, "version_main": version_main,
                 "version_sub": version_sub, "end": end})
    report.info("name=%r magic=%#x add_sum=%#x items_nr=%d valid_len=%#x (%d)"
                % (name, magic, add_sum, items_nr, valid_len, valid_len))
    report.info("end=%#x header_size=%#x item_size=%#x" %
                (end, TOC1_HEADER_SIZE, TOC1_ITEM_SIZE))

    report.check("TOC1 magic", magic == TOC1_MAGIC,
                 "%#x expected %#x" % (magic, TOC1_MAGIC))
    report.check("TOC1 end magic", end == TOC1_END_MAGIC,
                 "%#x expected %#x" % (end, TOC1_END_MAGIC))
    report.check("TOC1 valid_len <= 966,656",
                 0 < valid_len <= TOC1_MAX_VALID_LEN,
                 "%#x (limit %#x)" % (valid_len, TOC1_MAX_VALID_LEN))
    report.check("TOC1 valid_len fits in file",
                 offset + valid_len <= len(data),
                 "%#x <= %#x" % (offset + valid_len, len(data)))
    # The useful boot_package window is 0x10000..0xFC000 (the GPT starts at 0xFC000).
    report.check("TOC1 does not reach the SPI GPT",
                 offset + valid_len <= 0xFC000 or offset != TOC1_OFFSET,
                 "end=%#x GPT=%#x" % (offset + valid_len, 0xFC000))
    table_end = TOC1_HEADER_SIZE + items_nr * TOC1_ITEM_SIZE
    report.check("TOC1 item count sane", 0 < items_nr <= 64, str(items_nr))
    report.check("TOC1 item table fits valid_len", table_end <= valid_len,
                 "%#x <= %#x" % (table_end, valid_len))
    if 0 < valid_len <= len(data) - offset and valid_len % 4 == 0:
        calc = u32_sum(data[offset:offset + valid_len], 0x14)
        info["calculated_add_sum"] = calc
        report.check("TOC1 add_sum", calc == add_sum,
                     "stored=%#x calculated=%#x" % (add_sum, calc))

    if items_nr > 64 or table_end > valid_len or offset + table_end > len(data):
        return info, ranges

    table_ranges = [(offset, offset + table_end, "toc1-header-table")]
    items: List[Dict[str, Any]] = []
    for i in range(items_nr):
        base = offset + TOC1_HEADER_SIZE + i * TOC1_ITEM_SIZE
        raw = data[base:base + TOC1_ITEM_SIZE]
        if len(raw) < TOC1_ITEM_SIZE:
            break
        iname = raw[0:64].split(b"\x00")[0].decode("ascii", "replace")
        doff, dlen, enc, typ, run, index = struct.unpack_from("<6I", raw, 64)
        iend = struct.unpack_from("<I", raw, 0x16C)[0]
        item = {"index": i, "name": iname, "data_offset": doff,
                "data_len": dlen, "encrypt": enc, "type": typ,
                "run_addr": run, "index_field": index, "end": iend,
                "abs_start": offset + doff, "abs_end": offset + doff + dlen}
        items.append(item)
        report.info("#%d %-10s off=%#x len=%#x abs=[%#x..%#x) end=%#x"
                    % (i, iname, doff, dlen, offset + doff,
                       offset + doff + dlen, iend))
        report.check("item %d name" % i, bool(iname), repr(iname))
        report.check("item %d end magic" % i, iend == TOC1_ITEM_END_MAGIC,
                     "%#x" % iend)
        report.check("item %d 1 KiB aligned" % i, doff % TOC1_ITEM_ALIGN == 0,
                     "offset=%#x align=%#x" % (doff, TOC1_ITEM_ALIGN))
        report.check("item %d after item table" % i, doff >= table_end,
                     "offset=%#x table_end=%#x" % (doff, table_end))
        report.check("item %d length non-zero" % i, dlen > 0, str(dlen))
        report.check("item %d within valid_len" % i,
                     doff + dlen <= valid_len,
                     "end=%#x valid_len=%#x" % (doff + dlen, valid_len))
        report.check("item %d within file" % i,
                     offset + doff + dlen <= len(data),
                     "end=%#x file=%#x" % (offset + doff + dlen, len(data)))
        if dlen > 0:
            ranges.append((offset + doff, offset + doff + dlen,
                           "toc1:%s" % iname))
    info["items"] = items

    # Item data must not overlap the item table or another item.
    ordered = sorted(table_ranges + ranges, key=lambda x: (x[0], x[1]))
    overlaps = []
    for a, b in zip(ordered, ordered[1:]):
        if b[0] < a[1]:
            overlaps.append({"a": a[2], "b": b[2], "start": b[0], "end": min(a[1], b[1])})
    report.check("TOC1 item/table overlap", not overlaps,
                 "; ".join("%s/%s at %#x" % (o["a"], o["b"], o["start"])
                           for o in overlaps) if overlaps else "none")
    info["overlaps"] = overlaps
    return info, ranges


def find_env(data: bytes, parts: List[Dict[str, Any]], args: argparse.Namespace,
             report: ic.Report) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, int, str]]]:
    candidates = []
    for p in parts:
        if p["name"] == "env" and p["first_lba"] <= p["last_lba"]:
            candidates.append((p["abs_start"], p["abs_end"], "gpt:env"))
            break
    if args.env_offset is not None:
        candidates.insert(0, (parse_num(args.env_offset),
                              parse_num(args.env_offset) + parse_size(args.env_size),
                              "cli"))
    # A common Allwinner fallback: the first environment copy at 0x120000.
    candidates.append((0x120000, 0x140000, "fallback:0x120000"))
    for start, end, how in candidates:
        start = max(0, min(start, len(data)))
        end = max(start, min(end, len(data)))
        if end - start < 8:
            continue
        region = data[start:end]
        stored = struct.unpack_from("<I", region, 0)[0]
        calc = zlib.crc32(region[4:]) & 0xFFFFFFFF
        if stored == calc:
            return ({"start": start, "end": end, "how": how,
                     "stored_crc32": stored, "calculated_crc32": calc,
                     "size": end - start}, (start, end, "env"))
    # No valid candidate: report the GPT/fallback region anyway for diagnosis.
    if candidates:
        start, end, how = candidates[0]
        start = max(0, min(start, len(data)))
        end = max(start, min(end, len(data)))
        region = data[start:end]
        stored = struct.unpack_from("<I", region, 0)[0] if len(region) >= 4 else 0
        calc = zlib.crc32(region[4:]) & 0xFFFFFFFF if len(region) >= 4 else 0
        return ({"start": start, "end": end, "how": how,
                 "stored_crc32": stored, "calculated_crc32": calc,
                 "size": end - start}, (start, end, "env"))
    return None, None


def parse_env_entries(data: bytes, start: int, end: int) -> List[str]:
    entries: List[str] = []
    pos = start
    # Some Allwinner environments have one leading NUL before the first key.
    while pos < end and data[pos] == 0:
        pos += 1
    while pos < end:
        nxt = data.find(b"\x00", pos, end)
        if nxt < 0:
            break
        raw = data[pos:nxt]
        if not raw:
            break
        try:
            entries.append(raw.decode("utf-8", "replace"))
        except Exception:
            entries.append(repr(raw))
        pos = nxt + 1
    return entries


def validate_env(data: bytes, gpt_parts: List[Dict[str, Any]],
                 args: argparse.Namespace, report: ic.Report) -> Dict[str, Any]:
    report.section("U-Boot environment")
    env, rng = find_env(data, gpt_parts, args, report)
    if env is None:
        report.check("environment found", False, "no env partition or fallback")
        return {}
    region = data[env["start"]:env["end"]]
    stored = struct.unpack_from("<I", region, 0)[0]
    calc = zlib.crc32(region[4:]) & 0xFFFFFFFF
    report.info("range=%#x..%#x (%s) size=%d" %
                (env["start"], env["end"], env["how"], env["size"]))
    report.info("stored_crc32=%#x calculated_crc32=%#x" % (stored, calc))
    report.check("env CRC32", stored == calc,
                 "stored=%#x calculated=%#x" % (stored, calc))
    entries = parse_env_entries(data, env["start"] + 4, env["end"])
    env["entries"] = len(entries)
    env["sample"] = entries[:8]
    report.info("entries=%d sample=%r" % (len(entries), entries[:6]))
    report.check("env has entries", len(entries) > 0, str(len(entries)))
    return env


def validate_gpt(data: bytes, path: str, base: int,
                 report: ic.Report) -> Tuple[Dict[str, Any], List[Tuple[int, int, str]]]:
    report.section("SPI GPT")
    out: Dict[str, Any] = {"base_offset": base, "partitions": []}
    used: List[Tuple[int, int, str]] = []
    if base < 0 or base + 1024 > len(data):
        report.check("GPT base within file", False, "%#x" % base)
        return out, used

    mbr = data[base:base + 512]
    report.check("MBR signature", mbr[510:512] == b"\x55\xAA",
                 mbr[510:512].hex())
    pmbr = None
    for i in range(4):
        rec = mbr[446 + i * 16:446 + (i + 1) * 16]
        if len(rec) == 16 and rec[4] == 0xEE:
            pmbr = rec
            break
    if pmbr is None:
        report.check("protective MBR type 0xEE", False, "no 0xEE record")
    else:
        start_lba = struct.unpack_from("<I", pmbr, 8)[0]
        nr_sects = struct.unpack_from("<I", pmbr, 12)[0]
        out["pmbr"] = {"start_lba": start_lba, "sectors": nr_sects}
        report.check("protective MBR starts at LBA 1", start_lba == 1,
                     str(start_lba))
        report.check("protective MBR covers disk",
                     nr_sects == 0xFFFFFFFF or nr_sects >= (len(data) - base) // 512 - 1,
                     "%d sectors" % nr_sects)

    res = ic.parse_gpt_file(
        path, base_offset=base, sector_size=512,
        require_backup=False, file_size=len(data))
    out["parser"] = res
    h = res.get("header") or {}
    if h:
        # Compute the header CRC independently so the report shows both values.
        hsize = int(h.get("header_size", 92) or 92)
        hdr_calc = None
        if 0 < hsize <= 512 and base + 512 + hsize <= len(data):
            tmp = bytearray(data[base + 512:base + 512 + hsize])
            tmp[16:20] = b"\x00\x00\x00\x00"
            hdr_calc = zlib.crc32(tmp) & 0xFFFFFFFF
            h["header_crc_calc"] = hdr_calc
        report.check("GPT signature", h.get("signature") == b"EFI PART",
                     repr(h.get("signature")))
        report.check("GPT header CRC32", bool(h.get("header_crc_ok")),
                     "stored=%#x calc=%s" %
                     (h.get("header_crc32", 0),
                      "%#x" % hdr_calc if hdr_calc is not None else "n/a"))
        report.check("GPT my_lba == 1", h.get("my_lba") == 1,
                     str(h.get("my_lba")))
        report.check("GPT entry array within disk",
                     h.get("partition_entry_lba", 0) >= 2 and
                     h.get("partition_entry_lba", 0) + h.get("entry_sectors", 0) <=
                     (len(data) - base) // 512,
                     "lba=%s entries=%s" % (h.get("partition_entry_lba"),
                                            h.get("entry_sectors")))
        report.check("GPT first/last usable sane",
                     0 <= h.get("first_usable_lba", -1) <= h.get("last_usable_lba", -1) <
                     (len(data) - base) // 512,
                     "%#x..%#x" % (h.get("first_usable_lba", -1),
                                   h.get("last_usable_lba", -1)))
        report.check("GPT last_usable within flash",
                     base + (h.get("last_usable_lba", 0) + 1) * 512 <= len(data),
                     "end=%#x flash=%#x" %
                     (base + (h.get("last_usable_lba", 0) + 1) * 512, len(data)))
        report.check("GPT entry array CRC32", bool(res.get("entries_crc_ok")),
                     "stored=%#x" % h.get("partition_entry_array_crc32", 0))
        entry_bytes = h.get("entry_bytes", 0)
        used.append((base, min(len(data), base + 1024 + entry_bytes), "gpt"))
        out["backup"] = res.get("backup")
        if res.get("backup", {}).get("present"):
            report.check("backup GPT header", True, "present")
            report.check("backup GPT entries CRC32",
                         bool(res["backup"].get("entries_crc_ok")), "")
        else:
            report.check("backup GPT present", False,
                         "absent (Allwinner SPI-NOR convention)", warn=True)

    parts = res.get("partitions", [])
    out["partitions"] = parts
    names = set()
    for p in parts:
        valid = p["first_lba"] <= p["last_lba"]
        report.check("partition %r first <= last" % p["name"], valid,
                     "%#x..%#x" % (p["first_lba"], p["last_lba"]))
        if not valid:
            continue
        report.check("partition %r after first_usable" % p["name"],
                     p["first_lba"] >= h.get("first_usable_lba", 0),
                     "%#x" % p["first_lba"])
        report.check("partition %r before last_usable" % p["name"],
                     p["last_lba"] <= h.get("last_usable_lba", 0),
                     "last=%#x limit=%#x" % (p["last_lba"],
                                              h.get("last_usable_lba", 0)))
        report.check("partition %r within flash" % p["name"],
                     p["abs_end"] <= len(data),
                     "end=%#x flash=%#x" % (p["abs_end"], len(data)))
        if p["name"] in names:
            report.check("partition name unique %r" % p["name"], False, "duplicate")
        names.add(p["name"])
        a = max(0, p["abs_start"])
        b = min(len(data), p["abs_end"])
        if b > a:
            used.append((a, b, "gpt:%s" % p["name"]))

    overlaps = ic.find_overlaps((a, b, n) for a, b, n in used
                                if "gpt:" in n and n != "gpt")
    report.check("GPT partition overlap", not overlaps,
                 "; ".join("%s/%s at %#x" % (o["a"], o["b"], o["start"])
                           for o in overlaps) if overlaps else "none")
    out["overlaps"] = overlaps
    return out, used


def validate(args: argparse.Namespace) -> int:
    report = ic.Report()
    warnings: List[str] = []
    errors: List[str] = []
    report.section("Cubie A5E SPI NOR image validation")
    report.info("tool=%s version=%s generated=%s" % (SCRIPT, VERSION, utc_now()))
    path = args.image
    ic.refuse_block_device(path, allow=False)
    if not os.path.isfile(path):
        sys.stderr.write("error: not a regular file: %s\n" % path)
        return 2
    size = os.path.getsize(path)
    report.info("path=%s size=%d (%s)" % (path, size, ic.human_size(size)))
    sha = ic.sha256_file(path)
    report.info("sha256=%s" % sha)
    expected = parse_size(args.expected_size)
    report.check("file size == %s" % ic.human_size(expected), size == expected,
                 "%d bytes" % size)
    if size != expected:
        warnings.append("unexpected image size")

    with open(path, "rb") as f:
        data = f.read()

    boot0 = validate_boot0(data, report)
    toc1, toc_ranges = validate_toc1(data, parse_num(args.toc_offset), report)

    base = parse_num(args.logical_offset_sectors) * 512
    gpt, gpt_used = validate_gpt(data, path, base, report)
    env = validate_env(data, gpt.get("partitions", []), args, report)

    report.section("Free ranges / overlaps")
    used: List[Tuple[int, int, str]] = []
    if boot0.get("length"):
        used.append((0, min(size, int(boot0["length"])), "boot0"))
    if toc1.get("valid_len"):
        start = int(toc1["offset"])
        used.append((start, min(size, start + int(toc1["valid_len"])), "toc1"))
    used.extend(gpt_used)
    if env and not any(n == "gpt:env" for _, _, n in used):
        used.append((env["start"], env["end"], "env"))
    overlaps = ic.find_overlaps(used)
    report.check("structural overlap", not overlaps,
                 "; ".join("%s/%s at %#x..%#x" % (o["a"], o["b"], o["start"], o["end"])
                           for o in overlaps) if overlaps else "none")
    free = ic.free_ranges([(a, b) for a, b, _ in used], size)
    total_free = sum(b - a for a, b in free)
    report.info("occupied ranges:")
    for a, b, n in sorted(used):
        report.info("  %#010x..%#010x %-8s %s" % (a, b, n, ic.human_size(b - a)))
    report.info("free ranges (%d, total %s):" % (len(free), ic.human_size(total_free)))
    for a, b in free:
        report.info("  %#010x..%#010x %s" % (a, b, ic.human_size(b - a)))

    result = report.to_json()
    result.update({
        "tool": SCRIPT, "version": VERSION, "generated_utc": utc_now(),
        "image": os.path.abspath(path), "size": size, "sha256": sha,
        "expected_size": expected,
        "boot0": boot0, "toc1": toc1, "gpt": gpt, "env": env,
        "free_ranges": ic.ranges_to_json(free),
        "overlaps": overlaps,
        "warnings": report.warnings,
        "errors": report.errors,
    })
    if args.json:
        ic.write_json(args.json, jsonable(result))
    text = report.render()
    if args.report:
        ic.write_text(args.report, text)
    sys.stdout.write(text)
    if errors or report.errors:
        sys.stdout.write("\nFAILED: %d error(s)\n" % len(report.errors))
        return 1
    sys.stdout.write("\nOK (%d warning(s))\n" % len(report.warnings))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Validate a Cubie A5E 16 MiB SPI NOR image.")
    ap.add_argument("image", help="SPI NOR raw image file")
    ap.add_argument("--expected-size", default="16M", help="expected file size (default 16M)")
    ap.add_argument("--toc-offset", default="0x10000", help="TOC1 offset (default 0x10000)")
    ap.add_argument("--logical-offset-sectors", default=str(SPINOR_LOGICAL_OFFSET_SECTORS),
                    help="CONFIG_SPINOR_LOGICAL_OFFSET in 512-byte sectors (default 2016)")
    ap.add_argument("--env-offset", help="override env offset")
    ap.add_argument("--env-size", default="128K", help="env region size for --env-offset")
    ap.add_argument("--json", help="JSON report path")
    ap.add_argument("--report", help="text report path")
    args = ap.parse_args(argv)
    return validate(args)


if __name__ == "__main__":
    raise SystemExit(main())