#!/usr/bin/env bash
set -euo pipefail

# Reproducible offline builder for:
#   1. dtb-slot-a-gen2-cldo1on-spinor.dtb  (enables SPI0 + W25Q128FW flash@0 on PC2/PC3/PC4/PC12)
#   2. dtb-nvme-only-gen2-cldo1on.dtb      (NVMe-only /firmware/android/boot_devices)
#
# Base DTB: dtb-slot-a-gen2-cldo1on.dtb (SHA-256 prefix: 6134ac2f)

WS="/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe"
STAGE="$WS/patches/android/option-a-v2/sd-bootstrap/slot-b-rev1"
BASE_DTB="$STAGE/dtb-slot-a-gen2-cldo1on.dtb"
OUT_SPINOR="$STAGE/dtb-slot-a-gen2-cldo1on-spinor.dtb"
OUT_NVME="$STAGE/dtb-nvme-only-gen2-cldo1on.dtb"
EXPECTED_SHA_PREFIX="6134ac2f"
TARGET_BOOT_DEVICES="soc@3000000/4800000.pcie"

for tool in dtc fdtget fdtput python3 diff sha256sum stat; do
    command -v "$tool" >/dev/null 2>&1 || { echo "ERROR: missing required tool: $tool" >&2; exit 1; }
done

if [[ ! -f "$BASE_DTB" ]]; then
    echo "ERROR: base DTB not found: $BASE_DTB" >&2
    exit 1
fi

BASE_SHA="$(sha256sum "$BASE_DTB" | awk '{print $1}')"
BASE_SIZE="$(stat -c '%s' "$BASE_DTB")"
echo "Base DTB: $BASE_DTB"
echo "Base SHA-256: $BASE_SHA"
echo "Base size: $BASE_SIZE bytes"

if [[ "$BASE_SHA" != "${EXPECTED_SHA_PREFIX}"* ]]; then
    echo "ERROR: base DTB SHA-256 ($BASE_SHA) does not start with $EXPECTED_SHA_PREFIX" >&2
    exit 1
fi

TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT

DTS_ORIG="$TMPDIR/orig.dts"
DTS_SPINOR="$TMPDIR/spinor.dts"
DTS_SPINOR_RT="$TMPDIR/spinor_rt.dts"
DTS_NVME_RT="$TMPDIR/nvme_rt.dts"
TMP_SPINOR_DTB="$TMPDIR/dtb-slot-a-gen2-cldo1on-spinor.dtb"
TMP_NVME_DTB="$TMPDIR/dtb-nvme-only-gen2-cldo1on.dtb"

# Decompile base DTB
dtc -q -I dtb -O dts -o "$DTS_ORIG" "$BASE_DTB"

# ------------------------------------------------------------------------------
# 1. Build dtb-slot-a-gen2-cldo1on-spinor.dtb
# ------------------------------------------------------------------------------
echo ""
echo "=== Building $(basename "$OUT_SPINOR") ==="

python3 - "$DTS_ORIG" "$DTS_SPINOR" <<'PY'
import re
import sys

src_path, dst_path = sys.argv[1], sys.argv[2]
src = open(src_path, "r", encoding="utf-8").read()

# Safety checks: no existing spi0@0/1/2 nodes or PC2/PC3/PC4/PC12 pin claims
for node in ("spi0@0 {", "spi0@1 {", "spi0@2 {"):
    if node in src:
        raise SystemExit(f"ERROR: unexpected existing node {node!r} in base DTS")
for pin in ('"PC2"', '"PC3"', '"PC4"', '"PC12"'):
    if pin in src:
        raise SystemExit(f"ERROR: pin {pin} already referenced in base DTS")

# Verify no duplicate phandles in base DTS
base_ph = [int(m, 16) for m in re.findall(r"phandle = <0x([0-9a-fA-F]+)>", src)]
if len(base_ph) != len(set(base_ph)):
    raise SystemExit("ERROR: duplicate phandles detected in base DTS")
print(f"Base phandles: count={len(base_ph)}, max=0x{max(base_ph):x}")

# Locate pinctrl@2000000 block and verify spi1@0 anchor is inside it
pinctrl_idx = src.find("\t\tpinctrl@2000000 {")
if pinctrl_idx < 0:
    raise SystemExit("ERROR: /soc@3000000/pinctrl@2000000 not found")
pin_anchor = "\t\t\tspi1@0 {\n"
if src.count(pin_anchor) != 1:
    raise SystemExit("ERROR: expected exactly one spi1@0 anchor inside pinctrl@2000000")
if src.find(pin_anchor) < pinctrl_idx:
    raise SystemExit("ERROR: spi1@0 anchor appears before pinctrl@2000000")

spi0_pins_block = """\t\t\tspi0_pins_a: spi0@0 {
\t\t\t\tpins = "PC2", "PC4", "PC12";
\t\t\t\tfunction = "spi0";
\t\t\t\tdrive-strength = <0x0a>;
\t\t\t};

\t\t\tspi0_pins_b: spi0@1 {
\t\t\t\tpins = "PC3", "PC15", "PC16";
\t\t\t\tfunction = "spi0";
\t\t\t\tdrive-strength = <0x0a>;
\t\t\t\tbias-pull-up;
\t\t\t};

\t\t\tspi0_pins_c: spi0@2 {
\t\t\t\tpins = "PC2", "PC3", "PC4", "PC12", "PC15", "PC16";
\t\t\t\tfunction = "gpio_in";
\t\t\t\tdrive-strength = <0x0a>;
\t\t\t};

"""

patched = src.replace(pin_anchor, spi0_pins_block + pin_anchor, 1)

# Disable /soc@3000000/sdmmc@4022000 so it does not claim PC15/PC16 (spi0_wp/spi0_hold)
sdmmc2_pattern = re.compile(
    r"(\t\tsdmmc@4022000 \{\n.*?\n)"
    r"\t\t\tstatus = \"okay\";\n",
    re.DOTALL,
)
sdmmc2_matches = list(sdmmc2_pattern.finditer(patched))
if len(sdmmc2_matches) != 1:
    raise SystemExit(f"ERROR: expected 1 match for sdmmc@4022000 status=okay, found {len(sdmmc2_matches)}")
sm = sdmmc2_matches[0]
if "\t\t};\n" in sm.group(1):
    raise SystemExit("ERROR: sdmmc@4022000 regex crossed node boundary")
patched = patched[:sm.start()] + sm.group(1) + '\t\t\tstatus = "disabled";\n' + patched[sm.end():]

# Locate and patch /soc@3000000/spi@4025000
spi0_pattern = re.compile(
    r"(\t\tspi@4025000 \{\n.*?\n)"
    r"\t\t\tstatus = \"disabled\";\n"
    r"(\t\t\tphandle = <0x[0-9a-fA-F]+>;\n)"
    r"\t\t\};\n",
    re.DOTALL,
)
matches = list(spi0_pattern.finditer(patched))
if len(matches) != 1:
    raise SystemExit(f"ERROR: expected 1 match for spi@4025000, found {len(matches)}")

m = matches[0]
# Guard against accidentally spanning across another node
if "\t\t};\n" in m.group(1):
    raise SystemExit("ERROR: spi@4025000 regex crossed node boundary")

replacement = (
    f"{m.group(1)}"
    '\t\t\tstatus = "okay";\n'
    "\t\t\tclock-frequency = <50000000>;\n"
    '\t\t\tpinctrl-names = "default", "sleep";\n'
    "\t\t\tpinctrl-0 = <&spi0_pins_a &spi0_pins_b>;\n"
    "\t\t\tpinctrl-1 = <&spi0_pins_c>;\n"
    "\t\t\tsunxi,spi-bus-mode = <0x10>;\n"
    "\t\t\tsunxi,spi-cs-mode = <0x01>;\n"
    "\t\t\tsunxi,spi-num-cs = <1>;\n"
    "\t\t\tspi_slave_mode = <0>;\n"
    f"{m.group(2)}"
    "\n"
    "\t\t\tflash@0 {\n"
    '\t\t\t\tcompatible = "winbond,w25q128fw", "jedec,spi-nor";\n'
    "\t\t\t\treg = <0x00>;\n"
    "\t\t\t\tspi-max-frequency = <24000000>;\n"
    "\t\t\t\tspi-rx-bus-width = <1>;\n"
    "\t\t\t\tspi-tx-bus-width = <1>;\n"
    "\t\t\t};\n"
    "\t\t};\n"
)

patched = patched[:m.start()] + replacement + patched[m.end():]

with open(dst_path, "w", encoding="utf-8", newline="\n") as f:
    f.write(patched)
PY

# Compile with dtc (dtc resolves &spi0_pins_{a,b,c} and assigns unique non-colliding phandles)
dtc -q -I dts -O dtb -o "$TMP_SPINOR_DTB" "$DTS_SPINOR"
cp -f "$TMP_SPINOR_DTB" "$OUT_SPINOR"

# ------------------------------------------------------------------------------
# 2. Build dtb-nvme-only-gen2-cldo1on.dtb
# ------------------------------------------------------------------------------
echo ""
echo "=== Building $(basename "$OUT_NVME") ==="

cp -f "$BASE_DTB" "$TMP_NVME_DTB"
ORIG_BOOT_DEVICES="$(fdtget -t s "$TMP_NVME_DTB" /firmware/android boot_devices)"
if [[ "$ORIG_BOOT_DEVICES" == "$TARGET_BOOT_DEVICES" ]]; then
    echo "NOTE: base /firmware/android/boot_devices is already \"$TARGET_BOOT_DEVICES\"; preserving exact base DTB bytes."
else
    fdtput -t s "$TMP_NVME_DTB" /firmware/android boot_devices "$TARGET_BOOT_DEVICES"
fi
cp -f "$TMP_NVME_DTB" "$OUT_NVME"

# ------------------------------------------------------------------------------
# 3. Verify both DTBs
# ------------------------------------------------------------------------------
verify_common() {
    local dtb="$1"
    local label="$2"
    local expect_spi0="$3"

    echo ""
    echo "=== Verification: $label ==="
    echo "Path: $dtb"
    echo "Size: $(stat -c '%s' "$dtb") bytes"
    echo "SHA-256: $(sha256sum "$dtb" | awk '{print $1}')"

    echo -n "fdtget /soc@3000000/spi@4025000 status: "
    local spi_status
    spi_status="$(fdtget -t s "$dtb" /soc@3000000/spi@4025000 status)"
    echo "$spi_status"
    if [[ "$spi_status" != "$expect_spi0" ]]; then
        echo "ERROR: expected spi0 status=$expect_spi0, got $spi_status" >&2
        exit 1
    fi

    echo -n "fdtget /soc@3000000/spi@4025000/flash@0 compatible: "
    if [[ "$expect_spi0" == "okay" ]]; then
        local flash_compat
        flash_compat="$(fdtget -t s "$dtb" /soc@3000000/spi@4025000/flash@0 compatible)"
        echo "$flash_compat"
        if [[ "$flash_compat" != "winbond,w25q128fw jedec,spi-nor" ]]; then
            echo "ERROR: unexpected flash@0 compatible: $flash_compat" >&2
            exit 1
        fi
        echo -n "fdtget /soc@3000000/spi@4025000/flash@0 spi-max-frequency: "
        fdtget -t u "$dtb" /soc@3000000/spi@4025000/flash@0 spi-max-frequency
        echo -n "fdtget /soc@3000000/spi@4025000 clock-frequency: "
        fdtget -t u "$dtb" /soc@3000000/spi@4025000 clock-frequency
        echo -n "fdtget /soc@3000000/spi@4025000 pinctrl-names: "
        fdtget -t s "$dtb" /soc@3000000/spi@4025000 pinctrl-names
        echo -n "fdtget /soc@3000000/spi@4025000 pinctrl-0: "
        fdtget -t x "$dtb" /soc@3000000/spi@4025000 pinctrl-0
        echo -n "fdtget /soc@3000000/spi@4025000 pinctrl-1: "
        fdtget -t x "$dtb" /soc@3000000/spi@4025000 pinctrl-1
        echo -n "fdtget /soc@3000000/spi@4025000 spi_slave_mode: "
        fdtget -t u "$dtb" /soc@3000000/spi@4025000 spi_slave_mode
    else
        if fdtget -t s "$dtb" /soc@3000000/spi@4025000/flash@0 compatible >/dev/null 2>&1; then
            echo "PRESENT (ERROR)"
            exit 1
        else
            echo "(absent, as expected)"
        fi
    fi

    echo -n "fdtget /firmware/android boot_devices: "
    local boot_dev
    boot_dev="$(fdtget -t s "$dtb" /firmware/android boot_devices)"
    echo "$boot_dev"
    if [[ "$boot_dev" != "$TARGET_BOOT_DEVICES" ]]; then
        echo "ERROR: expected boot_devices=$TARGET_BOOT_DEVICES, got $boot_dev" >&2
        exit 1
    fi

    local reg_base="/soc@3000000/s_twi0@7081400/pmu@34/regulators@0"
    local cldo1_name
    cldo1_name="$(fdtget -t s "$dtb" "$reg_base/cldo1" regulator-name)"
    echo "fdtget cldo1 regulator-name: $cldo1_name"
    for reg in cldo1 dcdc4 cldo4 vmid; do
        if fdtget -p "$dtb" "$reg_base/$reg" | grep -qx "regulator-always-on"; then
            echo "fdtget $reg regulator-always-on: PRESENT"
        else
            echo "ERROR: $reg missing regulator-always-on" >&2
            exit 1
        fi
    done

    echo -n "fdtget /soc@3000000/pcie@4800000 max-link-speed: "
    local link_speed
    link_speed="$(fdtget -t u "$dtb" /soc@3000000/pcie@4800000 max-link-speed)"
    echo "$link_speed"
    if [[ "$link_speed" != "2" ]]; then
        echo "ERROR: expected max-link-speed=2, got $link_speed" >&2
        exit 1
    fi

    # Validate phandle uniqueness and pinctrl phandle resolution
    python3 - "$dtb" "$expect_spi0" <<'PY'
import re, subprocess, sys
from collections import Counter

dtb_path, expect_spi0 = sys.argv[1], sys.argv[2]
dts = subprocess.check_output(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb_path], text=True)
phandles = [int(m, 16) for m in re.findall(r"phandle = <0x([0-9a-fA-F]+)>", dts)]
dups = {hex(k): v for k, v in Counter(phandles).items() if v > 1}
if dups:
    raise SystemExit(f"ERROR: duplicate phandles found: {dups}")
print(f"Phandle check: count={len(phandles)}, unique={len(set(phandles))}, max=0x{max(phandles):x}, duplicates=0")

if expect_spi0 == "okay":
    p0 = [int(x, 16) for x in subprocess.check_output(
        ["fdtget", "-t", "x", dtb_path, "/soc@3000000/spi@4025000", "pinctrl-0"], text=True
    ).split()]
    p1 = [int(x, 16) for x in subprocess.check_output(
        ["fdtget", "-t", "x", dtb_path, "/soc@3000000/spi@4025000", "pinctrl-1"], text=True
    ).split()]
    pa = int(subprocess.check_output(
        ["fdtget", "-t", "x", dtb_path, "/soc@3000000/pinctrl@2000000/spi0@0", "phandle"], text=True
    ).strip(), 16)
    pb = int(subprocess.check_output(
        ["fdtget", "-t", "x", dtb_path, "/soc@3000000/pinctrl@2000000/spi0@1", "phandle"], text=True
    ).strip(), 16)
    pc = int(subprocess.check_output(
        ["fdtget", "-t", "x", dtb_path, "/soc@3000000/pinctrl@2000000/spi0@2", "phandle"], text=True
    ).strip(), 16)
    assert p0 == [pa, pb], f"pinctrl-0 {p0} != [spi0@0={pa}, spi0@1={pb}]"
    assert p1 == [pc], f"pinctrl-1 {p1} != [spi0@2={pc}]"
    print(f"Pinctrl resolution OK: spi0@0={hex(pa)}, spi0@1={hex(pb)}, spi0@2={hex(pc)}")
PY
}

verify_common "$OUT_SPINOR" "dtb-slot-a-gen2-cldo1on-spinor.dtb" "okay"
dtc -q -I dtb -O dts -o "$DTS_SPINOR_RT" "$OUT_SPINOR"
echo ""
echo "--- Round-trip diff: base vs dtb-slot-a-gen2-cldo1on-spinor.dtb ---"
diff -u "$DTS_ORIG" "$DTS_SPINOR_RT" || true

verify_common "$OUT_NVME" "dtb-nvme-only-gen2-cldo1on.dtb" "disabled"
dtc -q -I dtb -O dts -o "$DTS_NVME_RT" "$OUT_NVME"
echo ""
echo "--- Round-trip diff: base vs dtb-nvme-only-gen2-cldo1on.dtb ---"
if diff -u "$DTS_ORIG" "$DTS_NVME_RT"; then
    echo "(no differences)"
fi

echo ""
echo "=== DONE: Summary ==="
ls -l "$OUT_SPINOR" "$OUT_NVME"
sha256sum "$BASE_DTB" "$OUT_SPINOR" "$OUT_NVME"
