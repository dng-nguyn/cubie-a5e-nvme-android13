# Phase 4 Root-Cause Summary & Offline Track B Prep (2026-12-20)

## 1. `v11-rootcause` Live Experiment Matrix (4A–4E)

Kernel build (final deadlock-free direct `pcie_flr` rebuild in `out-exp-diag`):
- `Image`: `ecceb040299d7e11b9b6b2d14bc20025f5f924ab5d16e8b4c3214d2c2f044d9f`
- `vmlinux.symvers`: `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3` (100% stock ABI)
- `boot_b-msiack-diag-v11-rootcause.img`: `bd14c7a1d176eba0a75ad7dd3f801c000662fece64e321722698a85da3aa11ef`

| Test | Log (`uart-sd-bootstrap-nvme-20261220-*.txt`) | Initial CTO / Action | Identify `DB_WR` → `CQE` (µs / ms) | `POST_ID` / `FINAL` | Verdict |
|---|---|---|---:|---|---|
| **4A** `recov-flr` (old `pci_try_reset_function` `48b9b8c5…`) | `152140` | Self-deadlocked in `nvme0.state=resetting` | N/A | N/A | HANG (power-cycled) |
| **4A** `recov-flr` (direct `pcie_flr`, `bd14c7a1…`) | `160201` | Initial CTO at `7.174 s`; `PM9EXP recov_flr devcap=0x10008fc2 ret=0`; RP left with `CS=00100000`, `RCMD=00000000`, `LC=3011` (Gen1 ×1), `RP UE=0x00004000`, `RP CE=0x00002001` | `145` → **timeout (-4)** | `FINAL` (+502.6 ms): `csts=0x3 ue=0x0 ce=0x0 rst=0x0` | `Identify Controller failed (-4)`, `nvme0` removed |
| **4B** `ep-cto6` (`DC2=0x0006`, CTO Range B 65–210 ms) | `153505` | Initial CTO at `7.174 s` | `106` → `138,050` (**137.944 ms**) | `csts=0x3 ue=0x4000 ce=0x0 rst=0x24` | `PASS 240/240` |
| **4B** `ep-cto6` #2 | `153920` | Initial CTO at `7.174 s` | `122` → `138,069` (**137.947 ms**) | `csts=0x3 ue=0x4000 ce=0x0 rst=0x24` | `PASS 240/240` |
| **4C** `prescan-ctrlreset` (clean controller reset before initial scan) | `154310` | `ctrl_reset queued ret=0 csts=0x1` (no initial CTO) | `93` → `168` (**75 µs**) | `FINAL` (+521.7 ms): `csts=0x1 ue=0x0 ce=0x0 rst=0x0` | `PASS 240/240` |
| **4C** `prescan-ctrlreset` #2 | `154645` | `ctrl_reset queued ret=0 csts=0x1` (no initial CTO) | `104` → `183` (**79 µs**) | `FINAL` (+529.4 ms): `csts=0x1 ue=0x0 ce=0x0 rst=0x0` | `PASS 240/240` |
| **4D** `prescan-retrain` (link retrain padded to 200 ms) | `155019` | `link_retrain pre=0xb012 post=0xf012 dt_ms=9`; still hit CTO at `7.414 s` | `106` → `44,428` (**44.322 ms**) | `csts=0x3 ue=0x4000 ce=0x0 rst=0x24` | `PASS 240/240` |
| **4D** `prescan-retrain` #2 | `155357` | `link_retrain pre=0xb012 post=0xf012 dt_ms=8`; still hit CTO at `7.414 s` | `107` → `44,489` (**44.382 ms**) | `csts=0x3 ue=0x4000 ce=0x0 rst=0x24` | `PASS 240/240` |
| **4E** `prescan-delay200` (matched 200 ms delay control) | `155739` | `delay200 done csts=0x1`; still hit CTO at `7.414 s` | `105` → `44,428` (**44.323 ms**) | `csts=0x3 ue=0x4000 ce=0x0 rst=0x24` | `PASS 240/240` |

## 2. Key Technical Conclusions
1. **Observed fact — CTO genuinely governs recovery Identify latency:** Shifting EP `DC2` from `0x0000` (Range 0: ~44.3–51.2 ms across 7 runs) to `0x0006` (Range B 65–210 ms) shifted recovery Identify completion to **137.944 / 137.947 ms** (within 3 µs across two runs). Thus the first post-reset Identify completion is lost/unanswered until PCIe CTO fires, after which PM9B1 raises `CSTS.CFS=1` and still completes subsequent commands normally.
2. **Observed fact — Clean controller-only reset before initial scan eliminated both CTOs (2/2):** `4C prescan-ctrlreset` yielded **75 / 79 µs** Identify latency with zero AER errors (`UE=0`, `CE=0`, `RST=0`) through `FINAL`, whereas PCIe link retrain (`4D`, 0/2) and a matched 200 ms delay (`4E`, 0/1) both still hit initial CTO and ~44.3 ms recovery Identify CTO.
3. **Observed fact — Direct `pcie_flr()` broke Root Port state (`4A`):** Without full RC/bus command restoration, `pcie_flr()` left the Allwinner Root Port with `PCI_COMMAND=0x0000` (`CS=00100000`, `RCMD=00000000`, `LC=3011` Gen1 ×1, `RP UE=0x4000`, `RP CE=0x2001`), causing post-FLR Identify timeout (-4) and controller removal. Do not use `recov-flr`.
4. **Decision for Phase 5:** Ship the clean, non-diagnostic production baseline (`boot_b-msiack.img` `c96ddaae…`, `vendor_boot_b-gen2-cldo1on-waitdrive.img` `e80bc59e…`, `init_boot_b-waitdrive.img` `5fc54f96…`, `env_a-nvme-ll4-bd2.img` `ed28bffd…`, `vbmeta_a-nvme-ll4-bd2.img` `dc8d4d5b…`) for the first SD-free cold boot test. Keep `4C prescan-ctrlreset` in reserve if U-Boot→Linux PCIe handoff triggers initial CTO/CFS.

## 3. Parallel Offline Track B Deliverables (SPI NOR & SD-Free Prep)
- **SPI NOR tool kernel (`out-spinor-tool`):** `Image` `2c8142829e2dc791211d5068e2b08be42aa41ecf2b4c3ad7d07b14e70b651360`, `vmlinux.symvers` `10777206f65bf44cf3a3b2eacace9e567d201ff02709d89f613c5007b57aacff` (`missing=0 changed=0 added=74` vs stock ABI).
- **SPI NOR boot pair (`slot-b-rev1\`):**
  - `boot_b-spinor-tool.img`: `81534b1b821c50b810953ef0f3ee1f2a5c677dcd892d168b32feab6d2482157f`
  - `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img`: `607968591006e35c56a8c160a662e5fdc5e3345435769d3f3795325e1ca88dc4`
  - `dtb-slot-a-gen2-cldo1on-spinor.dtb`: `b16d18aec607a3c9456d700198438b5b63b4bcf934783d3bccbb27ce3d71ff15`
- **SPI NOR + NVMe slot-A candidate (`images\spinor-candidate-ll4-bd2\`):**
  - `cubie-a5e-spinor-ll4-bd2.img`: `1cce4af9ba6a76d7844204c4de0b381e2f9c018cd1a017b535192b0743730f07` (`16,777,216` B, `aw-prod`, `loglevel=4`, `bootdelay=2`)
  - `env_a-nvme-ll4-bd2.img`: `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` (`262,144` B)
  - `vbmeta_a-nvme-ll4-bd2.img`: `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` (`131,072` B, `Algorithm: NONE`, `Flags=0`, no-FEC `vendor_dlkm` root `e4727b55…`)
  - Reusable builder: `scripts\build_vbmeta_a_nvme.ps1`
- **`aw-prod` U-Boot PCIe handoff audit (in reserve if needed):**
  - No 50 ms settle between `PL11=1` and `PH11=0` (`drivers/pci/pcie_sunxi_rc.c:416-423`).
  - `pci_init()` called twice overall (`drivers/sunxi_flash/nvme_blk.c:32`, `board/sunxi/board_common.c:826`).
  - `sunxi_pcie_exit()` (`drivers/pci/pcie-sunxi-plat.c:379-388`) does not call `sunxi_pcie_plat_ltssm_disable()`.
