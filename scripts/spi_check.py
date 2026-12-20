"""Read-only guard for the single A5E SPI flasher boot."""
from pathlib import Path
import subprocess,hashlib
out=Path(__file__).resolve().parent
project=Path('C:/Users/Admin/Desktop/Cubie-A5E-NVMe')
target='192.168.1.209:5555'
adb=['C:/Users/Admin/Downloads/platform-tools/adb.exe','-s',target]
def call(*args,timeout=90):
    p=subprocess.run(adb+list(map(str,args)),capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError((p.returncode,p.stdout[-512:],p.stderr[-512:]))
    return p.stdout
def sh(c,timeout=90):return call('shell',c,timeout=timeout).decode('utf-8','replace').strip()
def require(ok,msg):
    if not ok: raise RuntimeError('STOP '+msg)
def check(c,val):
    s=sh(c);print(c,repr(s),flush=True);require(s==val,c)
def sha(b):return hashlib.sha256(b).hexdigest()
def guard():
    check('getprop ro.product.device','a527-radxa-a5')
    check('getprop sys.boot_completed','1')
    check('getprop ro.boot.slot_suffix','_a')
    check('getprop ro.boot.boot_devices','soc@3000000/4800000.pcie')
    check('su 0 id -u','0')
    check('su 0 readlink -f /dev/block/by-name/super','/dev/block/nvme0n1p11')
    check('su 0 readlink -f /dev/block/by-name/userdata','/dev/block/nvme0n1p28')
    check('su 0 cat /sys/class/nvme/nvme0/model','SAMSUNG MZ9L4128HCHQ-00BH1')
    check('su 0 cat /sys/class/nvme/nvme0/state','live')
    check('su 0 cat /sys/class/mtd/mtd0/type','nor')
    check('su 0 cat /sys/class/mtd/mtd0/size','16777216')
    check('su 0 cat /sys/class/mtd/mtd0/erasesize','4096')
    dev=sh('su 0 readlink -f /sys/class/mtd/mtd0/device');print(dev)
    require('4025000' in dev and 'spi0.0' in dev,'SPI0 chip select')
    check('su 0 cat /sys/bus/spi/devices/spi0.0/spi-nor/partname','w25q128fw')
    check('su 0 cat /sys/bus/spi/devices/spi0.0/spi-nor/jedec_id','ef6018')
    print(sh('su 0 cat /proc/mtd; su 0 ls -l /dev/mtd*'))
if __name__=='__main__':guard()
