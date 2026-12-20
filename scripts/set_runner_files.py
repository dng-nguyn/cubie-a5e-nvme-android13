#!/usr/bin/env python3
"""Update the FILES dict entries in run_sd_bootstrap_boot.py.

Usage: set_runner_files.py key=filename:sha256 [key=filename:sha256 ...]
(reads the hash from the staged file if sha256 is omitted: key=filename)
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe")
STAGE = ROOT / "patches" / "android" / "option-a-v2" / "sd-bootstrap" / "slot-b-rev1"
RUNNER = ROOT / "scripts" / "run_sd_bootstrap_boot.py"


def main():
    s = RUNNER.read_text(encoding="utf-8")
    for item in sys.argv[1:]:
        if "=" not in item:
            raise SystemExit("bad arg: %s" % item)
        key, val = item.split("=", 1)
        if ":" in val:
            name, sha = val.rsplit(":", 1)
        else:
            name = val
            sys.path.insert(0, str(ROOT / "scripts"))
            from run_slot_b_autoreboot_test import file_sha
            sha = file_sha(STAGE / name)
        s2, n = re.subn(
            r'"%s": \("[^"]+", "[0-9a-f]{64}"\)' % re.escape(key),
            '"%s": ("%s", "%s")' % (key, name, sha),
            s, count=1,
        )
        if n != 1:
            raise SystemExit("runner line not found: %s" % key)
        s = s2
        print("%s = %s %s" % (key, name, sha[:12]))
    RUNNER.write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()