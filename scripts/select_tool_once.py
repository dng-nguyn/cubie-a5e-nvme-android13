"""Reuse the installed flasher on SD B only if the full image set checks out."""
import sys, os, time, hashlib, zlib, serial
from pathlib import Path
out=Path(__file__).resolve().parent
project=Path('C:/Users/Admin/Desktop/Cubie-A5E-NVMe')
sys.path.insert(0,str(project/'scripts'))
import run_sd_bootstrap_boot as sd
sha=lambda b:hashlib.sha256(b).hexdigest()
def require(ok,msg):
    if not ok: raise SystemExit('STOP '+msg)
def read(c): return sd.sh(c,timeout=40)[0].strip()
require(sd.TARGET=='192.168.1.209:5555','wrong target')
files=dict(sd.FILES)
files['boot_b']=('boot_b-spinor-tool.img','81534b1b821c50b810953ef0f3ee1f2a5c677dcd892d168b32feab6d2482157f')
files['vendor_boot_b']=('vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img','807b6b28372bcb77af86862ba0ebbb56e5e81fc5cf74f9e83a42a1bf9cae3206')
paths=sd.verify_sd_recovery_targets(read,files)
require(len(paths)==9 and paths['misc']=='/dev/block/mmcblk0p12','target list')
require(read('su 0 dd if=/dev/block/mmcblk0 bs=512 skip=16 count=152 2>/dev/null | sha256sum').split()[0]=='655a7d27e315d7ba403a0995cd53b0d21c92e6c2d174777ff2d15a53c1e02beb','boot0')
for part,path in paths.items():
    if part=='misc': continue
    got=read('su 0 sha256sum '+path).split()[0]
    require(got==files[part][1],part)
    print('Verified unchanged',part,path,got)
dev=paths['misc']
current=sd.adb(['exec-out','su 0 dd if='+dev+' bs=1048576 2>/dev/null'],binary=True,timeout=90)
require(len(current)==16777216 and sha(current)=='c3d5a574dbae4b3a18e5cdad9e241e65be94248bc02771977998a257c7143b7b','misc source')
stamp=time.strftime('%Y%m%d-%H%M%S')
bak=out/('misc-before-'+stamp+'.img')
bak.write_bytes(current)
require(sha(bak.read_bytes())==sha(current),'local backup')
print('Backup',bak,sha(current))
new=(sd.STAGE/files['misc'][0]).read_bytes()
require(new[:2048]==current[:2048] and new[2080:]==current[2080:] and sha(new)==files['misc'][1],'misc delta')
require(zlib.crc32(new[2048:2076])==int.from_bytes(new[2076:2080],'little'),'boot control CRC')
print('Preflight passed. Only one 512-byte SD misc sector needs updating.')
if sys.argv[1:]!=['--select-and-reboot']: sys.exit(0)
sector=out/'boot-control-sector.bin'
sector.write_bytes(new[2048:2560])
tmp='/data/local/tmp/a5e-r2-control-'+stamp+'.bin'
sd.adb(['push',str(sector),tmp])
require(read('sha256sum '+tmp).split()[0]==sha(new[2048:2560]),'staging hash')
with serial.Serial('COM7',115200,timeout=0.1) as s, (out/('uart-tool-'+stamp+'.txt')).open('wb') as f:
    require(read('su 0 readlink -f /dev/block/by-name/misc')==dev and read('su 0 sha256sum '+dev).split()[0]==sha(current),'identity recheck')
    print(read('su 0 dd if='+tmp+' of='+dev+' bs=512 seek=4 count=1 conv=notrunc,fsync 2>&1'))
    require(read('su 0 sha256sum '+dev).split()[0]==sha(new),'post-write misc')
    read('rm -f '+tmp)
    print('Full SD misc readback matched. Rebooting to verified flasher.',f.name)
    sd.adb(['reboot'],timeout=12,check=False)
    stop=time.monotonic()+42
    while time.monotonic()<stop:
        data=s.read(4096)
        if data:
            f.write(data)
            f.flush()
    print('Captured',f.name)
