#!/usr/bin/env python3
# A real Windows Server in a virtual machine, updated and restarted by the whole of Nightshift through the real guest agent. Only Proxmox itself is imitated:
# the command 'qm' goes to the socket of the guest agent. Usage: real_winvm.py DIR IMAGE.vhdx VIRTIO.iso (DIR: room for the disk; needs /dev/kvm, qemu, ovmf, ntfs, sudo).
# IMAGE is the evaluation version of Microsoft: whoever runs this accepts its licence. Only for a throwaway computer.
import base64
import fcntl
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))


class Agent:
    """The guest agent of QEMU, one caller at a time."""

    def __init__(self, path, wait=10):
        self.lock = open(path + ".lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(wait)
        self.s.connect(path)
        self.buf, mark = b"", secrets.randbelow(1 << 30)
        self.s.sendall(b"\xff" + json.dumps({"execute": "guest-sync-delimited", "arguments": {"id": mark}}).encode() + b"\n")
        while True:         # whatever is left of an earlier caller comes first
            if self.line().rpartition(b"\xff")[2].strip() == json.dumps({"return": mark}).encode():
                return

    def line(self):
        while b"\n" not in self.buf:
            more = self.s.recv(65536)
            if not more:
                raise OSError("closed")
            self.buf += more
        one, _, self.buf = self.buf.partition(b"\n")
        return one

    def ask(self, what, **arg):
        self.s.sendall(json.dumps({"execute": what, **({"arguments": arg} if arg else {})}).encode() + b"\n")
        d = json.loads(self.line())
        if "error" in d:
            sys.exit(d["error"]["desc"])
        return d["return"]

    def close(self):
        self.s.close()
        self.lock.close()


def qm(a):
    """qm guest cmd|exec the way Proxmox answers; all else is imitated."""
    sock = os.environ["QGA"]
    if a[0] != "guest" or a[1] not in ("cmd", "exec"):
        os.execv(HERE + "/pbin/qm", ["qm", *a])
    try:
        if a[1] == "cmd":
            print(json.dumps(Agent(sock).ask("guest-" + a[3])))
            return 0
        i = a.index("--")
        opt, argv = a[3:i], a[i + 1:]
        data = {"input-data": base64.b64encode(sys.stdin.buffer.read()).decode()} if "--pass-stdin" in opt else {}
        end = time.monotonic() + int(opt[opt.index("--timeout") + 1])
        g = Agent(sock)
        pid = g.ask("guest-exec", path=argv[0], arg=argv[1:], **{"capture-output": True}, **data)["pid"]
        while True:
            d = g.ask("guest-exec-status", pid=pid)
            g.close()       # someone else may have a turn
            if d["exited"] or time.monotonic() > end:
                break
            time.sleep(.5)
            g = Agent(sock)
        for k in ("out-data", "err-data"):
            if k in d:
                d[k] = base64.b64decode(d[k]).decode("utf-8", "replace")
        d["exited"] = int(d["exited"])
        print(json.dumps(d))
        return 0
    except (OSError, ValueError):
        sys.exit("QEMU guest agent is not running")


UNATTEND = """<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
 <settings pass="oobeSystem">
  <component name="Microsoft-Windows-International-Core" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <InputLocale>en-US</InputLocale><SystemLocale>en-US</SystemLocale><UILanguage>en-US</UILanguage><UserLocale>en-US</UserLocale>
  </component>
  <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <OOBE><HideEULAPage>true</HideEULAPage><HideLocalAccountScreen>true</HideLocalAccountScreen><ProtectYourPC>3</ProtectYourPC></OOBE>
   <UserAccounts><AdministratorPassword><Value>%s</Value><PlainText>true</PlainText></AdministratorPassword></UserAccounts>
  </component>
 </settings>
</unattend>
"""
SETUP = """@echo off
pnputil /add-driver C:\\prep\\vioserial\\*.inf /install >C:\\prep\\log.txt 2>&1
msiexec /i C:\\prep\\qemu-ga-x86_64.msi /qn /l*v C:\\prep\\msi.txt
sc start QEMU-GA >>C:\\prep\\log.txt 2>&1
"""


# What Windows itself says about every service that ran before the update
SERVICES = r"""Get-Content "$env:ProgramFiles\pve-update\services.base" | Where-Object { $_ } | ForEach-Object {
$s = Get-CimInstance Win32_Service -Filter "Name='$_'"; $k = "HKLM:\SYSTEM\CurrentControlSet\Services\$_"
"service $_ $($s.State) $($s.StartMode) exit=$($s.ExitCode) ondemand=$(Test-Path "$k\TriggerInfo")" }
Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Service Control Manager'; Level=1,2,3} -MaxEvents 15 -ErrorAction SilentlyContinue | ForEach-Object { "$($_.TimeCreated.ToString('s')) $($_.Id) $($_.Message -replace '\s+', ' ')" }"""


def sh(*a, **k):
    return subprocess.run(a, check=True, **k)


def prepare(work, image, iso):
    """Puts the driver, the guest agent and the answers for the first start on the disk."""
    disk, m, cd = work + "/disk.qcow2", work + "/m", work + "/cd"
    sh("qemu-img", "create", "-q", "-f", "qcow2", "-b", os.path.realpath(image), "-F", "vhdx", disk)
    os.makedirs(m)
    os.makedirs(cd)
    sh("sudo", "modprobe", "nbd", "max_part=16")
    sh("sudo", "qemu-nbd", "-c", "/dev/nbd0", disk)
    time.sleep(3)
    sh("sudo", "partprobe", "/dev/nbd0")
    parts = json.loads(sh("lsblk", "-Jbo", "PATH,SIZE,TYPE", "/dev/nbd0", capture_output=True, text=True).stdout)["blockdevices"]
    parts = [p for d in parts for p in [d, *d.get("children", [])] if p["type"] == "part"]
    sh("sudo", "ntfs-3g", max(parts, key=lambda p: int(p["size"]))["path"], m)
    sh("sudo", "mount", "-o", "loop,ro", iso, cd)
    sh("sudo", "mkdir", "-p", m + "/prep/vioserial", m + "/Windows/Setup/Scripts", m + "/Windows/Panther")
    sh("sudo", "cp", "-r", cd + "/vioserial/2k25/amd64/.", m + "/prep/vioserial/")
    sh("sudo", "cp", cd + "/guest-agent/qemu-ga-x86_64.msi", m + "/prep/")
    for name, text in (("Windows/Panther/unattend.xml", UNATTEND % (secrets.token_urlsafe(18) + "aA1!")), ("Windows/Setup/Scripts/SetupComplete.cmd", SETUP.replace("\n", "\r\n"))):
        sh("sudo", "tee", f"{m}/{name}", input=text.encode(), stdout=subprocess.DEVNULL)
    sh("sudo", "umount", m)
    sh("sudo", "umount", cd)
    sh("sudo", "qemu-nbd", "-d", "/dev/nbd0")
    return disk


def main(work, image, iso):
    os.makedirs(work, exist_ok=True)
    work, t0, bad = os.path.realpath(work), time.time(), []
    sock = work + "/qga"
    say = lambda x: print(f"\n=== {x} ({time.time() - t0:.0f} s)", flush=True)

    def t(name, good):
        print(("ok    " if good else "FAIL  ") + name, flush=True)
        if not good:
            bad.append(name)
    say("preparing the disk")
    disk = prepare(work, image, iso)
    shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.fd", work + "/vars.fd")
    say("first start of Windows")
    vm = subprocess.Popen(["qemu-system-x86_64", "-enable-kvm", "-machine", "q35", "-cpu", "host,hv_relaxed,hv_vapic,hv_time,hv_spinlocks=0x1fff", "-smp", "4", "-m", "10240",
                           "-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd", "-drive", f"if=pflash,format=raw,file={work}/vars.fd",
                           "-drive", f"file={disk},if=none,id=d,cache=unsafe,discard=unmap", "-device", "ide-hd,drive=d", "-nic", "user,model=e1000e", "-display", "none", "-vga", "std",
                           "-device", "virtio-serial", "-chardev", f"socket,path={sock},server=on,wait=off,id=g", "-device", "virtserialport,chardev=g,name=org.qemu.guest_agent.0",
                           "-monitor", f"unix:{work}/mon,server,nowait", "-rtc", "base=localtime"])

    def look(name):         # what is on the screen, for when something hangs
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(work + "/mon")
            s.sendall(f"screendump {work}/{name}.ppm\ninfo status\n".encode())
            time.sleep(3)
            print(s.recv(65536).decode(errors="replace")[-200:], f"qemu ended: {vm.poll()}", flush=True)
        subprocess.run("free -m; df -h .; uptime", shell=True, cwd=work)
    os.makedirs(work + "/bin")
    os.symlink(os.path.realpath(__file__), work + "/bin/qm")
    env = {"QGA": sock, "PVU_POLL": "2", "PVU_LANG": "en"}

    def inside(*argv):
        r = subprocess.run([work + "/bin/qm", "guest", "exec", "101", "--timeout", "60", "--", *argv], env={**os.environ, **env}, capture_output=True, text=True)
        return json.loads(r.stdout).get("out-data", "").strip() if r.returncode == 0 else ""
    power = lambda text: inside("powershell.exe", "-NoProfile", "-EncodedCommand", base64.b64encode(("$ProgressPreference = 'SilentlyContinue'\n" + text).encode("utf-16-le")).decode())
    version = lambda: inside("cmd.exe", "/c", "ver").rpartition("Version ")[2].rstrip("]")
    booted = lambda: power("(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('s')")
    try:
        for _ in range(180):
            first, began = version(), booted()      # PowerShell itself is ready later than the guest agent
            if vm.poll() is None and first and began:
                break
            time.sleep(10)
        else:
            look("screen")
            t("Windows starts and the guest agent answers", False)
            return 1
        t(f"Windows starts and the guest agent answers: {first}", bool(first and began))
        code = open(HERE + "/cluster_test.py").read()
        ns = {"__file__": HERE + "/cluster_test.py", "__name__": "x"}
        exec(compile(code[:code.index("\ndef ")], "cluster", "exec"), ns)      # the imitated Proxmox of the other tests
        s = ns["Cl"]("win")
        s.g(101, "win01", kind="vm", ostype="win11")

        def nightshift(*a):
            e = {**s.env(), **env, "PATH": f"{work}/bin:{s.env()['PATH']}"}
            r = subprocess.run([sys.executable, HERE + "/../../nightshift", *a], env=e, capture_output=True, text=True)
            print(r.stdout[-6000:] + r.stderr[-3000:], flush=True)
            last = sorted(x.path for x in os.scandir(s.d + "/log") if x.is_dir())[-1]
            print(open(last + "/101.log", errors="replace").read()[-9000:] if a[0] == "run" else "", flush=True)
            return r.stdout, json.load(open(last + "/state.json"))["jobs"][0]
        say("looking for updates")
        _, j = nightshift("check", "101", "--plain")
        t(f"it finds updates: {j['msg']}", j["result"] == "ok" and j["updated"] > 0)
        say("updating, with restarts")
        text, j = nightshift("run", "101", "--reboot", "--plain")
        if bad or j["result"] != "ok":
            look("after")
        for _ in range(60):
            now, again = version(), booted()
            if now and again:
                break
            time.sleep(10)
        print(power(SERVICES), flush=True)
        t(f"updated: {j['msg']}", j["result"] == "ok" and j["updated"] > 0)
        t(f"Windows restarted: {began} -> {again}", bool(again) and again != began)
        t(f"and it really is a newer one: {first} -> {now}", bool(now) and [int(x) for x in now.split(".")] > [int(x) for x in first.split(".")])
        say("once more")
        _, j = nightshift("run", "101", "--reboot", "--plain")
        t(f"nothing is left to do: {j['msg']}", j["result"] in ("ok", "uptodate"))
        _, j = nightshift("check", "101", "--plain")
        t(f"nothing is left to install: {j['msg']}", j["result"] == "uptodate" or j["left"] == 0)
        if bad:
            look("screen")
    finally:
        vm.kill()
    print("\nall good" if not bad else "")
    return len(bad)


if __name__ == "__main__":
    sys.exit(qm(sys.argv[1:]) if os.path.basename(sys.argv[0]) == "qm" else main(*sys.argv[1:4]))
