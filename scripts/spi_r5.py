from spi_check import *
import sys
tool=project/'tools/a5e_mtd_tool'
img=out/'r5/pack/cubie-a5e-spinor-candidate.img'
old=out/'r4/pack/cubie-a5e-spinor-candidate.img'
prev='533eee13fd568ffef44cfe819584ca7b7123c53be7af3c017c73ba1338d669d1'
wanted='a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93'
toolsha='9b2ae59f1c137d0e43ec4833cc5273a7fa2886770eee0ce1919268c6d3cc4161'
require(sha(tool.read_bytes())==toolsha and sha(img.read_bytes())==wanted and sha(old.read_bytes())==prev,'local inputs')
remote='/data/local/tmp/cubie-spi-r5-'+wanted[:12]
exe=remote+'/a5e_mtd_tool'
image=remote+'/flash.img'
def remote_sha(p,h):
    got=sh('su 0 sha256sum '+p).split()[0];print(p,got,flush=True);require(got==h,'remote digest '+p)
def dump(name,ref):
    b=call('exec-out','su 0 dd if=/dev/mtd0ro bs=65536 count=256 2>/dev/null')
    require(len(b)==16777216,'dump length '+str(len(b)))
    print('Full readback',name,sha(b),flush=True)
    (out/name).write_bytes(b)
    require(b==ref.read_bytes() and (out/name).read_bytes()==b,'readback contents')
guard()
if sys.argv[1:]==['--prepare']:
    dump('spi-r4-before.bin',old)
    sh('mkdir '+remote)
    call('push',tool,exe)
    call('push',img,image)
    sh('chmod 700 '+exe)
elif sys.argv[1:]==['--apply']:
    require(sha((out/'spi-r4-before.bin').read_bytes())==prev,'prewrite backup')
    remote_sha('/dev/mtd0ro',prev)
else: raise SystemExit('select --prepare or --apply')
remote_sha(exe,toolsha);remote_sha(image,wanted)
info=sh('su 0 '+exe+' info /dev/mtd0')
print(info)
require(all(k in info for k in ['MTD_NORFLASH','size: 16777216 (0x1000000)','erasesize: 4096 (0x1000)']),'geometry')
cmd='su 0 '+exe+' flash /dev/mtd0 '+image
check(cmd+' --dry-run','dry_run=1 unchanged=4094 would_write=2 written=0 verified=0')
if sys.argv[1:]==['--apply']:
    print('Applying verified R5 build to mtd0',flush=True)
    result=sh(cmd,timeout=240)
    print(result,flush=True)
    dump('spi-r5-after.bin',img)
    remote_sha('/dev/mtd0ro',wanted)
    require(result=='unchanged=4094 written=2 verified=4096','unexpected write count')
    sh('rm -f '+exe+' '+image+' && rmdir '+remote+' && sync')
    print('SPI verified and temporary staging removed.')

