<#
.SYNOPSIS
  Build an unsigned (Algorithm: NONE, Flags: 0) 128 KiB vbmeta_a image for
  SD-free NVMe slot-A boot, preserving the fixed NVMe super hashtrees
  (including vendor_dlkm e4727b55... with FEC=0) and vbmeta_system/vbmeta_vendor
  chain descriptors.

.EXAMPLE
  .\scripts\build_vbmeta_a_nvme.ps1

.EXAMPLE
  .\scripts\build_vbmeta_a_nvme.ps1 `
    -VendorBoot patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\vendor_boot_b-diag-v11-prescan-ctrlreset.img `
    -Out images\spinor-candidate-ll4-bd2\vbmeta_a-nvme-ll4-bd2-ctrlreset.img
#>
[CmdletBinding()]
param(
  [string]$BaseVbmeta = "patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\vbmeta_b.img",
  [string]$Boot       = "patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\boot_b-msiack.img",
  [string]$VendorBoot = "patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\vendor_boot_b-gen2-cldo1on-waitdrive.img",
  [string]$InitBoot   = "patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\init_boot_b-waitdrive.img",
  [string]$Dtbo       = "patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\dtbo_b.img",
  [string]$Out        = "images\spinor-candidate-ll4-bd2\vbmeta_a-nvme-ll4-bd2.img",
  [int]$PartitionSize = 131072
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Resolve-RepoPath([string]$p) {
  if ([System.IO.Path]::IsPathRooted($p)) { return $p }
  return (Join-Path $Root $p)
}

$pBase = Resolve-RepoPath $BaseVbmeta
$pBoot = Resolve-RepoPath $Boot
$pVB   = Resolve-RepoPath $VendorBoot
$pIB   = Resolve-RepoPath $InitBoot
$pDtbo = Resolve-RepoPath $Dtbo
$pOut  = Resolve-RepoPath $Out

$MakeScript = Join-Path $Root "scripts\make_complete_vbmeta_a.py"
$AvbTool    = Join-Path $Root "research\src\aosp-avb\avbtool.py"

python $MakeScript `
  --stock-vbmeta $pBase `
  --boot $pBoot `
  --vendor-boot $pVB `
  --init-boot $pIB `
  --dtbo $pDtbo `
  --algorithm NONE `
  --flags 0 `
  --partition-size $PartitionSize `
  --out $pOut

if ($LASTEXITCODE -ne 0) {
  throw "make_complete_vbmeta_a.py failed with exit code $LASTEXITCODE"
}

Write-Host "=== avbtool info_image ==="
python $AvbTool info_image --image $pOut
if ($LASTEXITCODE -ne 0) {
  throw "avbtool info_image failed with exit code $LASTEXITCODE"
}
$h = (Get-FileHash $pOut -Algorithm SHA256).Hash.ToLower()
$len = (Get-Item $pOut).Length
Write-Host "OK: $pOut ($len bytes) sha256=$h"
