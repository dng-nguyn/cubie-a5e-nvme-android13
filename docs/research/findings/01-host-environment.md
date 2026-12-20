# Host Environment & Build Readiness

## Windows host
- OS: Windows (Win32 environment), 31.8 GB RAM, ~16.9 GB free at probe time.
- Disks:
  - `C:` 170.5 GB used / 19.3 GB free (tight for full AOSP checkout + build; AOSP often needs 250–350 GB)
  - `D:` 178.7 GB used / 65.5 GB free
  - `E:` 100.9 GB used / 18.3 GB free
- Tools on PATH: `adb`, `fastboot`, `git`, `python` (3.12), `curl`, `ssh`, `wsl`.
- Missing on PATH: `repo`, `docker`, `nvme`, `sunxi-fel`, `xfel`, `picocom`.

## WSL2 (Debian)
- Present and startable: `wsl.exe -d Debian`.
- Kernel: `6.18.58.1-microsoft-standard-WSL2` x86_64.
- Root filesystem: 1007 GB virtual disk, only 1.8 GB used, 954 GB available.
- Memory: 15 GiB total / ~14 GiB available; swap 4.0 GiB.
- Installed now: `python3`, `gcc`. Missing: `git`, `repo`, `make`, `aarch64-linux-gnu-gcc` (need install for builds).
- A harmless WSL warning appears about translating `F:\rust\cargo\bin` (PATH entry); does not prevent commands.

## Build capacity concern
- WSL has plenty of disk and ~14 GiB RAM, but full AOSP/Android 13 build generally wants 32 GB RAM (or large swap) and a big disk. Host has 32 GB total; WSL is currently capped ~16 GB.
- Could still do targeted source audits, U-Boot cross-compiles, kernel/module builds, image generation, and maybe AOSP with expanded WSL memory/swap if needed.
- Full `repo sync` + AOSP build should be planned carefully (likely expand WSL memory/swap or use D:/E: storage / build server).

## Network / target reachability notes
- Host has Ethernet `192.168.1.16/24`, Tailscale `100.86.143.11`; Wi-Fi currently link-local `169.254.x.x`.
- Board target `192.168.1.209` did not answer ICMP; `adb connect 192.168.1.209:5555` timed out (10060), no ARP entry. May be on another network/Tailscale/off; do not power-cycle or change board network while tasks are running.
- Unrelated phone `192.168.1.8:5555` reachable via ADB (Samsung SM-A520F, Android 11); never touched.
