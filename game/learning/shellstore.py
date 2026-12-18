"""The Deep Strata and the Kernel's Heart: storage and kernel internals for the simulated shell.

Two mixins for FileSystem, plus the setup and check blocks for every M5 shell challenge.

setup keys (beside the usual files/procs/services):
  storage:
    root: {size: 20G, used: 12G, inodes: 1310720, inodes_used: 190000}
    disks: {sdb: {size: 50G, parts: {sdb1: {size: 50G, fstype: ext4, label: archive, used: 2G,
                                            files: {/ledger.txt: "..."}}}}}
    mounted: {/mnt/archive: sdb1}
  sizes: {/var/log/huge.log: 4G}             # stand-in sizes for big files
  many: {/var/spool/tiles: 1500}              # that many tiny files (inode exhaustion)
  links: {/home/hero/current: releases/v2}   # symbolic links (path: target)
  hardlinks: {/home/hero/b.txt: /home/hero/a.txt}
  programs: {/usr/local/bin/lanternd: {opens: [...], writes: [...], connects: host:port, binds: 8080,
             needs_fds: 2000, ok: "...", fail: "...", daemon: true}}
  sysctl: {net.ipv4.ip_forward: "0"}
  ulimit: {soft: 1024, hard: 4096}
  perf: {cores: 4, load: [...], mem_mb: {...}, vm: {...}, disks: {sda: {...}}}
  dmesg: ["[ 812.4] Out of memory: Killed process 4242 (lanternd) ..."]
  cgroups: {/system.slice/lanternd.service: {memory.max: "268435456", memory.events: "oom_kill 3"}}
  selinux: Enforcing
  net: {...}                                  # see shellnet.py

check (under `sys:`): mounted {dir: dev}, unmounted [dir], fstab {dir: {device, options}}, df_below {dir: pct},
  inodes_below {dir: pct}, symlink {path: target}, hardlink [[a, b]], fstype {dev: type}, sysctl {key: value},
  sysctl_persist {key: value}, nofile N, plus everything check_net knows.
"""
from __future__ import annotations

import math
import posixpath
import re
from dataclasses import dataclass, field

from .shellcore import Node, Res, ShellError, Sink

STORE_MAN = {
    "ln": "ln [-s] [-f] TARGET LINK_NAME\n  Make a hard link (another name for the same inode), or with -s a symbolic link (a pointer to a path).",
    "stat": "stat [-c FORMAT] FILE\n  Show a file's inode, link count, size and permissions. -c '%i %h %s' prints chosen fields.",
    "readlink": "readlink [-f] LINK\n  Print where a symbolic link points. -f resolves it all the way.",
    "df": "df [-h] [-i] [-T] [PATH]\n  Free space per mounted filesystem. -h human sizes, -i inodes instead of bytes.",
    "du": "du [-s] [-h] [-a] [-d N] [PATH...]\n  Space used under each directory. du -sh * | sort -h finds the biggest.",
    "lsblk": "lsblk [-f]\n  List block devices (disks and partitions) as a tree. -f adds filesystem type and UUID.",
    "blkid": "blkid [DEVICE]\n  Print each filesystem's UUID and TYPE.",
    "mkfs": "mkfs -t TYPE DEVICE   (or mkfs.ext4 / mkfs.xfs DEVICE)\n  Make a new, empty filesystem. Erases the partition! Needs sudo.",
    "mount": "mount [DEVICE DIR] [-t TYPE] [-o OPTIONS] | mount -a | mount\n  Attach a filesystem at a directory. -a mounts everything in /etc/fstab. Needs sudo.",
    "umount": "umount DIR|DEVICE\n  Detach a filesystem (fails while anything still uses it). Needs sudo.",
    "findmnt": "findmnt [DIR]\n  Show mounted filesystems as a tree.",
    "strace": "strace [-e trace=file|network|openat] [-c] [-f] [-o FILE] COMMAND  |  strace -p PID\n"
              "  Show the system calls a program makes: the files it opens, and how each call ends.",
    "lsof": "lsof [-p PID] [-u USER] [-i [:PORT]] [+L1] [PATH]\n  List open files. +L1: files deleted but still held open.",
    "sysctl": "sysctl KEY | -a | -w KEY=VALUE | -p [FILE] | --system\n  Read or set kernel parameters (/proc/sys). -w needs sudo and lasts until reboot.",
    "ulimit": "ulimit -n [N] | -Hn | -a\n  Show or set this shell's limits. -n: open files.",
    "vmstat": "vmstat [DELAY [COUNT]]\n  r: runnable (CPU queue), b: blocked on I/O, si/so: swap in/out, us/sy/id/wa: CPU time.",
    "iostat": "iostat [-x] [DELAY [COUNT]]\n  Disk activity per device. -x: await (ms per I/O) and %util (how busy).",
    "free": "free [-h] [-m]\n  Memory and swap. 'available' is what new programs can really use.",
    "dmesg": "dmesg [-T] [-l err]\n  The kernel's own log: hardware, drivers, the OOM killer.",
    "lsns": "lsns [-t TYPE]\n  List namespaces and the processes in them.",
    "getenforce": "getenforce\n  Print SELinux's mode: Enforcing, Permissive or Disabled.",
    "sshd": "sshd -t | -T\n  -t: test /etc/ssh/sshd_config for errors. -T: print the settings sshd would use. Needs sudo.",
}

UNITS = {"": 1, "B": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}


def parse_size(v) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMGT]?)i?B?\s*", str(v), re.I)
    if not m:
        raise ValueError(f"bad size {v!r}")
    return int(float(m.group(1)) * UNITS[m.group(2).upper()])


def human(n: float) -> str:
    """df -h / du -h style: 1023, 1.5K, 12M, 4.0G."""
    for unit in ("", "K", "M", "G", "T"):
        if abs(n) < 1024 or unit == "T":
            if unit == "":
                return f"{int(n)}"
            return f"{n:.1f}{unit}" if n < 10 else f"{math.ceil(n)}{unit}"
        n /= 1024
    return str(n)


@dataclass
class Dev:
    name: str
    size: int
    kind: str = "part"  # disk | part | lvm
    parent: str | None = None
    fstype: str | None = None
    uuid: str = ""
    label: str = ""
    base_used: int = 0
    inodes: int = 0
    base_inodes: int = 0
    tree: Node | None = None
    mount: str | None = None
    saved: dict | None = None
    major: str = "8:0"


DEFAULT_SYSCTL = {"net.ipv4.ip_forward": "0", "vm.swappiness": "60", "fs.file-max": "9223372036854775807",
                  "net.core.somaxconn": "4096", "kernel.panic": "0", "vm.overcommit_memory": "0",
                  "net.ipv4.tcp_syncookies": "1", "kernel.pid_max": "4194304", "fs.inotify.max_user_watches": "65536"}
SSHD_KEYWORDS = {"port", "listenaddress", "permitrootlogin", "passwordauthentication", "pubkeyauthentication",
                 "kbdinteractiveauthentication", "challengeresponseauthentication", "usepam", "x11forwarding",
                 "printmotd", "acceptenv", "subsystem", "allowusers", "allowgroups", "denyusers", "maxauthtries",
                 "logingracetime", "clientaliveinterval", "clientalivecountmax", "permitemptypasswords",
                 "authorizedkeysfile", "hostkey", "loglevel", "protocol", "usedns", "allowtcpforwarding",
                 "maxsessions", "banner", "include", "permituserenvironment"}
DEFAULT_SSHD = ("# /etc/ssh/sshd_config\nPort 22\n#PermitRootLogin prohibit-password\nPubkeyAuthentication yes\n"
                "PasswordAuthentication yes\nKbdInteractiveAuthentication no\nUsePAM yes\nX11Forwarding yes\n"
                "PrintMotd no\nAcceptEnv LANG LC_*\nSubsystem sftp /usr/lib/openssh/sftp-server\n")


def sshd_effective(text: str) -> tuple[dict[str, str], list[str]]:
    """{keyword (lowercase): value} as sshd reads it: the FIRST time a keyword appears wins. Plus any errors."""
    eff, errors = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#")[0].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        key = parts[0].lower()
        if key == "match":
            break
        if key not in SSHD_KEYWORDS:
            errors.append(f"/etc/ssh/sshd_config line {n}: Bad configuration option: {parts[0]}")
            continue
        if len(parts) < 2:
            errors.append(f"/etc/ssh/sshd_config line {n}: missing argument.")
            continue
        eff.setdefault(key, parts[1].strip())
    return eff, errors


class StoreMixin:
    def init_store(self):
        self.devs: dict[str, Dev] = {}
        self.mounts: dict[str, str] = {}
        G = 1024 ** 3
        self.devs["sda"] = Dev("sda", 20 * G, "disk", major="8:0")
        self.devs["sda1"] = Dev("sda1", 512 * 1024 ** 2, "part", "sda", "vfat", "7A1F-33C2", "", 6 * 1024 ** 2,
                                0, 0, Node("/", True, 0o755, "root", "root"), major="8:1")
        self.devs["sda2"] = Dev("sda2", int(19.5 * G), "part", "sda", "ext4", "3e1c2b9a-5d6f-4c1e-9a7b-2f8e4d6c1a90",
                                "", int(6.4 * G), 1277952, 190000, self.root, major="8:2")
        self.mounts["/"] = "sda2"
        self.devs["sda2"].mount = "/"
        for d in ("sda", "sda1", "sda2"):
            self._write_raw(f"/dev/{d}", "", owner="root").mode = 0o660
        self._write_raw("/dev/null", "", owner="root").mode = 0o666
        self._attach("sda1", "/boot/efi")
        self._write_raw("/etc/fstab", "# <file system>  <mount point>  <type>  <options>  <dump>  <pass>\n"
                                      f"UUID={self.devs['sda2'].uuid}  /          ext4  errors=remount-ro  0  1\n"
                                      f"UUID={self.devs['sda1'].uuid}  /boot/efi  vfat  umask=0077         0  1\n",
                        owner="root")

    # ------------------------------------------------------------ devices and mounts
    def _dev(self, spec: str) -> Dev | None:
        spec = spec.strip()
        if spec.startswith("UUID="):
            return next((d for d in self.devs.values() if d.uuid and d.uuid == spec[5:].strip('"')), None)
        if spec.startswith("LABEL="):
            return next((d for d in self.devs.values() if d.label and d.label == spec[6:].strip('"')), None)
        name = spec[5:] if spec.startswith("/dev/") else spec
        if name.startswith("mapper/"):
            name = name[7:]
        return self.devs.get(name)

    def _attach(self, dev_name: str, path: str):
        dev = self.devs[dev_name]
        d = self._mkdir_raw(path, owner="root")
        dev.saved = d.children
        d.children = dev.tree.children
        dev.mount = path
        self.mounts[path] = dev_name

    def _detach(self, path: str):
        dev = self.devs[self.mounts.pop(path)]
        d = self.get(path)
        if d is not None and dev.saved is not None:
            d.children = dev.saved
        dev.saved, dev.mount = None, None

    def mount_of(self, path: str) -> str:
        path = self.abspath(path)
        best = "/"
        for m in self.mounts:
            if (path == m or path.startswith(m.rstrip("/") + "/")) and len(m) > len(best):
                best = m
        return best

    def _walk_files(self, start: str):
        """(path, node) for everything under start, not crossing into other mounts or following links."""
        node = self.get(start)
        if node is None:
            return
        stack = [(self.abspath(start), node)]
        while stack:
            p, n = stack.pop()
            yield p, n
            if n.is_dir and not n.target:
                for k, c in n.children.items():
                    cp = posixpath.join(p, k)
                    if cp in self.mounts and cp != start:
                        continue
                    if cp == "/proc" or cp == "/sys":
                        continue
                    stack.append((cp, c))

    def held_bytes(self, mount: str) -> int:
        total = 0
        for p in self.procs.values():
            for f in p.fds:
                if isinstance(f, dict) and f.get("deleted") and self.mount_of(f["path"]) == mount:
                    total += parse_size(f.get("size", 0))
        return total

    def usage(self, mount: str) -> tuple[int, int, int, int]:
        """(size, used, inodes, inodes used) for a mounted filesystem."""
        dev = self.devs[self.mounts[mount]]
        used, count = dev.base_used, dev.base_inodes
        for _, n in self._walk_files(mount):
            count += 1
            if not n.is_dir:
                used += max(4096, math.ceil(n.size / 4096) * 4096) if n.size else 0
        used += self.held_bytes(mount)
        inodes = dev.inodes or max(65536, count * 2)
        return dev.size, min(used, dev.size), inodes, min(count, inodes)

    def on_unlink(self, path: str, node: Node):
        if node.is_dir or self._refs(node):
            return  # another hard link still names this file
        for p in self.procs.values():
            for k, f in enumerate(p.fds):
                fpath = f if isinstance(f, str) else f.get("path")
                if fpath == path:
                    entry = {"path": path} if isinstance(f, str) else dict(f)
                    entry.update(deleted=True, size=node.size)
                    p.fds[k] = entry

    # ------------------------------------------------------------ links
    def cmd_ln(self, args):
        flags, paths = self._flags(args, "sfvnT", "ln")
        if len(paths) < 2:
            raise ShellError("ln: missing file operand" if not paths else f"ln: missing destination file operand after '{paths[0]}'")
        target, link = paths[0], paths[1]
        dest = self.lget(link)
        followed = self.get(link)
        # a link to a directory counts as that directory, unless -n: the classic `ln -sf new current` trap
        if dest is not None and ((dest.is_dir and not dest.target) or
                                 (dest.target and followed is not None and followed.is_dir and not {"n", "T"} & set(flags))):
            link = posixpath.join(link, posixpath.basename(target.rstrip("/")))
            dest = self.lget(link)
        parent, name = self._parent(link)
        if parent is None:
            raise ShellError(f"ln: failed to create link '{link}': No such file or directory")
        if not self.can(parent, "w"):
            raise ShellError(f"ln: failed to create link '{link}': Permission denied")
        if dest is not None:
            if "f" not in flags:
                raise ShellError(f"ln: failed to create {'symbolic ' if 's' in flags else 'hard '}link '{link}': File exists")
            del parent.children[name]
        if "s" in flags:
            parent.children[name] = Node(name, False, 0o777, self.user, self.user, target=target)
            return ""
        src = self.get(target)
        if src is None:
            raise ShellError(f"ln: failed to access '{target}': No such file or directory")
        if src.is_dir:
            raise ShellError(f"ln: {target}: hard link not allowed for directory")
        if self.mount_of(target) != self.mount_of(link):
            raise ShellError(f"ln: failed to create hard link '{link}' => '{target}': Invalid cross-device link")
        parent.children[name] = src
        return ""

    def cmd_readlink(self, args):
        flags, paths = self._flags(args, "fen", "readlink")
        if not paths:
            raise ShellError("readlink: missing operand")
        p = paths[0]
        if "f" in flags or "e" in flags:
            full = self.abspath(p)
            for _ in range(10):
                n = self.lget(full)
                if n is None:
                    return Res("", 1) if "e" in flags else full
                if not n.target:
                    break
                full = posixpath.normpath(n.target if n.target.startswith("/") else posixpath.join(posixpath.dirname(full), n.target))
            return full
        n = self.lget(p)
        if n is None or not n.target:
            return Res("", 1)
        return n.target

    def cmd_realpath(self, args):
        return self.cmd_readlink(["-f"] + [a for a in args if not a.startswith("-")])

    def cmd_truncate(self, args):
        size, paths, i = None, [], 0
        while i < len(args):
            if args[i] == "-s" and i + 1 < len(args):
                size, i = args[i + 1], i + 2
                continue
            if args[i].startswith("--size="):
                size = args[i][7:]
            elif not args[i].startswith("-"):
                paths.append(args[i])
            i += 1
        if size is None or not paths:
            raise ShellError("truncate: you must specify -s SIZE and a file")
        n_bytes = parse_size(size)
        for p in paths:
            node = self.get(p)
            if node is None:
                node = self._create(p, is_dir=False, cmd="truncate")
            if not self.can(node, "w"):
                raise ShellError(f"truncate: cannot open '{p}' for writing: Permission denied")
            node.content = node.content[:n_bytes]
            node.bulk = n_bytes if n_bytes > len(node.content) else 0
        return None

    def cmd_stat(self, args):
        fmt = None
        paths = []
        i = 0
        while i < len(args):
            if args[i] in ("-c", "--format") and i + 1 < len(args):
                fmt = args[i + 1]
                i += 2
                continue
            if args[i] == "-L":
                i += 1
                continue
            paths.append(args[i])
            i += 1
        if not paths:
            raise ShellError("stat: missing operand")
        out = []
        for p in paths:
            n = self.lget(p)
            if n is None:
                raise ShellError(f"stat: cannot statx '{p}': No such file or directory")
            kind = "symbolic link" if n.target else ("directory" if n.is_dir else
                                                      ("regular empty file" if not n.size else "regular file"))
            from .shellcore import mode_string
            ms = mode_string(n)
            octal = f"{n.mode & 0o7777:04o}"
            if fmt:
                rep = {"%i": str(self.inode(n)), "%h": str(self.nlink(n)), "%s": str(n.size), "%n": p, "%F": kind,
                       "%a": f"{n.mode & 0o7777:o}", "%A": ms, "%U": n.owner, "%G": n.group, "%N": f"'{p}'"
                       + (f" -> '{n.target}'" if n.target else "")}
                line = fmt
                for k, v in rep.items():
                    line = line.replace(k, v)
                out.append(line)
                continue
            blocks = 0 if n.target else math.ceil(n.size / 4096) * 8
            dev = self.devs[self.mounts[self.mount_of(p)]]
            out.append(f"  File: {p}" + (f" -> {n.target}" if n.target else ""))
            out.append(f"  Size: {n.size:<15}Blocks: {blocks:<10} IO Block: 4096   {kind}")
            out.append(f"Device: {dev.major.replace(':', ',')}\tInode: {self.inode(n):<11} Links: {self.nlink(n)}")
            out.append(f"Access: ({octal}/{ms})  Uid: ( {1000 if n.owner != 'root' else 0:>4}/{n.owner:>8})   "
                       f"Gid: ( {1000 if n.group != 'root' else 0:>4}/{n.group:>8})")
        return "\n".join(out)

    # ------------------------------------------------------------ df / du
    def cmd_df(self, args):
        flags, paths = self._flags([a for a in args if a not in ("--total",)], "hiTPkla", "df")
        mounts = sorted(self.mounts, key=lambda m: (m != "/", m))
        if paths:
            wanted = []
            for p in paths:
                if self.get(p) is None:
                    raise ShellError(f"df: {p}: No such file or directory")
                wanted.append(self.mount_of(p))
            mounts = list(dict.fromkeys(wanted))
        h = "h" in flags
        if "i" in flags:
            lines = [f"{'Filesystem':<15}{'Inodes':>9}{'IUsed':>8}{'IFree':>9} {'IUse%':>5} Mounted on"]
        else:
            lines = [f"{'Filesystem':<15}{'Size' if h else '1K-blocks':>10}{'Used':>10}{'Avail':>10} {'Use%':>4} Mounted on"]
            if "T" in flags:
                lines[0] = lines[0].replace("Filesystem     ", "Filesystem     Type  ")
        for m in mounts:
            dev = self.devs[self.mounts[m]]
            size, used, inodes, iused = self.usage(m)
            src = f"/dev/{dev.name}" if dev.kind != "lvm" else f"/dev/mapper/{dev.name}"
            if "i" in flags:
                pct = math.ceil(100 * iused / inodes) if inodes else 0
                lines.append(f"{src:<15}{inodes:>9}{iused:>8}{inodes - iused:>9} {str(pct) + '%':>5} {m}")
                continue
            avail = max(0, size - used)
            pct = math.ceil(100 * used / size) if size else 0
            fmt = human if h else (lambda b: str(b // 1024))
            typ = f"{dev.fstype or '-':<6}" if "T" in flags else ""
            lines.append(f"{src:<15}{typ}{fmt(size):>10}{fmt(used):>10}{fmt(avail):>10} {str(pct) + '%':>4} {m}")
        return "\n".join(lines)

    def _du_size(self, path: str, node: Node) -> int:
        """Disk usage in bytes, rounded to 4K blocks, not crossing mounts."""
        if node.target:
            return 0
        if not node.is_dir:
            return math.ceil(node.size / 4096) * 4096 if node.size else 0
        total = 4096
        for k, c in node.children.items():
            cp = posixpath.join(path, k)
            if cp in self.mounts:
                continue
            total += self._du_size(cp, c)
        return total

    def cmd_du(self, args):
        depth = None
        rest = []
        for a in args:
            m = re.fullmatch(r"(?:--max-depth=|-d)(\d+)", a)
            if m:
                depth = int(m.group(1))
            else:
                rest.append(a)
        if "-d" in rest:
            k = rest.index("-d")
            depth = int(rest[k + 1])
            rest = rest[:k] + rest[k + 2:]
        flags, paths = self._flags(rest, "shacxkm", "du")
        paths = paths or ["."]
        h = "h" in flags
        fmt = human if h else (lambda b: str(math.ceil(b / 1024)))
        out, grand = [], 0
        for p in paths:
            node = self.get(p)
            if node is None:
                self.err.write(f"du: cannot access '{p}': No such file or directory\n")
                continue
            if not self.can(node, "r") and node.is_dir:
                self.err.write(f"du: cannot read directory '{p}': Permission denied\n")
            size = self._du_size(self.abspath(p), node)
            grand += size
            if "s" in flags or not node.is_dir:
                out.append(f"{fmt(size)}\t{p}")
                continue
            rows = []

            def walk(rel, path, n, d):
                for k, c in sorted(n.children.items()):
                    cp = posixpath.join(path, k)
                    if cp in self.mounts or c.target:
                        continue
                    r = posixpath.join(rel, k) if rel != "." or p != "." else f"./{k}"
                    if c.is_dir:
                        walk(r, cp, c, d + 1)
                        if depth is None or d + 1 <= depth:
                            rows.append(f"{fmt(self._du_size(cp, c))}\t{r}")
                    elif "a" in flags and (depth is None or d + 1 <= depth):
                        rows.append(f"{fmt(self._du_size(cp, c))}\t{r}")
            walk(p, self.abspath(p), node, 0)
            out += rows + [f"{fmt(size)}\t{p}"]
        if "c" in flags:
            out.append(f"{fmt(grand)}\ttotal")
        return "\n".join(out)

    # ------------------------------------------------------------ block devices
    def cmd_lsblk(self, args):
        f = "-f" in args or "--fs" in args
        lines = [f"{'NAME':<12}{'FSTYPE':<7}{'LABEL':<9}{'UUID':<38}MOUNTPOINTS" if f else
                 f"{'NAME':<12}{'MAJ:MIN':<8}{'RM':>2}{'SIZE':>7}{'RO':>3} {'TYPE':<5}MOUNTPOINTS"]
        disks = [d for d in self.devs.values() if d.parent is None]
        for disk in sorted(disks, key=lambda d: d.name):
            kids = sorted([d for d in self.devs.values() if d.parent == disk.name], key=lambda d: d.name)
            for k, d in enumerate([disk] + kids):
                prefix = "" if d is disk else ("└─" if k == len(kids) else "├─")
                name = prefix + d.name
                if f:
                    lines.append(f"{name:<12}{d.fstype or '':<7}{d.label:<9}{d.uuid:<38}{d.mount or ''}")
                else:
                    lines.append(f"{name:<12}{d.major:<8}{0:>2}{human(d.size):>7}{0:>3} {d.kind:<5}{d.mount or ''}")
        return "\n".join(lines)

    def cmd_blkid(self, args):
        devs = [self._dev(a) for a in args] if args else [d for d in self.devs.values() if d.fstype]
        out = []
        for d in devs:
            if d is None or not d.fstype:
                continue
            label = f' LABEL="{d.label}"' if d.label else ""
            out.append(f'/dev/{d.name}:{label} UUID="{d.uuid}" TYPE="{d.fstype}"')
        return Res("\n".join(out) + "\n" if out else "", 0 if out else 2)

    def _mkfs(self, fstype: str, args):
        if self.user != "root":
            raise ShellError(f"mkfs.{fstype}: Permission denied while trying to determine filesystem size", 1)
        devs = [a for a in args if not a.startswith("-")]
        if not devs:
            raise ShellError(f"Usage: mkfs.{fstype} DEVICE", 1)
        d = self._dev(devs[-1])
        if d is None:
            raise ShellError(f"mkfs.{fstype}: The file {devs[-1]} does not exist and no size was specified.", 1)
        if d.mount:
            raise ShellError(f"mkfs.{fstype}: {devs[-1]} contains a mounted filesystem", 1)
        if d.kind == "disk" and any(x.parent == d.name for x in self.devs.values()):
            raise ShellError(f"mkfs.{fstype}: {devs[-1]} is a whole disk with partitions: format a partition instead", 1)
        d.fstype = fstype
        n = sum(map(ord, d.name + fstype))
        d.uuid = f"{n * 7919 % 99999999:08x}-{n % 9999:04x}-4{n % 999:03x}-8{n % 777:03x}-{n * 104729 % 999999999999:012x}"
        d.tree = Node("/", True, 0o755, "root", "root")
        d.tree.children["lost+found"] = Node("lost+found", True, 0o700, "root", "root")
        d.base_used = 24 * 1024 ** 2
        d.inodes = max(d.size // 16384, 1024)
        d.base_inodes = 11
        return (f"mke2fs 1.47.0 (5-Feb-2023)\nCreating filesystem with {d.size // 4096} 4k blocks and {d.inodes} inodes\n"
                f"Filesystem UUID: {d.uuid}\nWriting superblocks and filesystem accounting information: done")

    def cmd_mkfs(self, args):
        t = args[args.index("-t") + 1] if "-t" in args else "ext2"
        return self._mkfs(t, [a for a in args if a not in ("-t", t)])

    def cmd_mount(self, args):
        if not args or args == ["-l"]:
            out = []
            for m in sorted(self.mounts, key=len):
                d = self.devs[self.mounts[m]]
                out.append(f"/dev/{d.name} on {m} type {d.fstype} (rw,relatime)")
            out += ["proc on /proc type proc (rw,nosuid,nodev,noexec,relatime)",
                    "sysfs on /sys type sysfs (rw,nosuid,nodev,noexec,relatime)",
                    "tmpfs on /run type tmpfs (rw,nosuid,nodev,size=816452k,mode=755)"]
            return "\n".join(out)
        if self.user != "root":
            raise ShellError("mount: only root can do that.", 1)
        opts = []
        words = []
        i = 0
        while i < len(args):
            if args[i] in ("-t", "-o") and i + 1 < len(args):
                if args[i] == "-o":
                    opts += args[i + 1].split(",")
                i += 2
                continue
            words.append(args[i])
            i += 1
        if words == ["-a"] or "-a" in words:
            return self._mount_all()
        if len(words) == 1:
            entry = self._fstab_for(words[0])
            if entry is None:
                raise ShellError(f"mount: {words[0]}: can't find in /etc/fstab.", 1)
            words = [entry[0], entry[1]]
        src, target = words[0], words[1]
        return self._mount_one(src, target, "remount" in opts)

    def _mount_one(self, src: str, target: str, remount: bool = False):
        d = self._dev(src)
        tpath = self.abspath(target)
        if d is None:
            raise ShellError(f"mount: {tpath}: special device {src} does not exist.", 32)
        node = self.get(target)
        if node is None or not node.is_dir:
            raise ShellError(f"mount: {tpath}: mount point does not exist.", 32)
        if d.mount == tpath and remount:
            return None
        if d.mount:
            raise ShellError(f"mount: {tpath}: /dev/{d.name} already mounted on {d.mount}.", 32)
        if tpath in self.mounts:
            raise ShellError(f"mount: {tpath}: /dev/{self.mounts[tpath]} already mounted on {tpath}.", 32)
        if not d.fstype or d.tree is None or d.kind == "disk":
            raise ShellError(f"mount: {tpath}: wrong fs type, bad option, bad superblock on /dev/{d.name}, "
                             "missing codepage or helper program, or other error.", 32)
        self._attach(d.name, tpath)
        return None

    def _fstab_entries(self) -> list[tuple[str, ...]]:
        n = self.get("/etc/fstab")
        out = []
        for line in (n.content if n else "").splitlines():
            line = line.split("#")[0].split()
            if line:
                out.append(tuple(line))
        return out

    def _fstab_for(self, word: str):
        for e in self._fstab_entries():
            if len(e) >= 2 and (e[1] == self.abspath(word) or e[0] == word):
                return e
        return None

    def _mount_all(self):
        status, errs = 0, []
        for e in self._fstab_entries():
            if len(e) < 4:
                errs.append(f"mount: /etc/fstab: parse error: a line needs at least 4 fields: {' '.join(e)}")
                status = 64
                continue
            src, target, fstype, options = e[:4]
            if fstype == "swap" or "noauto" in options.split(",") or target in ("none",):
                continue
            d = self._dev(src)
            if d is not None and d.mount == self.abspath(target):
                continue
            if d is not None and d.fstype and fstype not in (d.fstype, "auto"):
                errs.append(f"mount: {target}: wrong fs type, bad option, bad superblock on /dev/{d.name}.")
                status = 32
                continue
            try:
                self._mount_one(src, target)
            except ShellError as ex:
                if "nofail" in options.split(","):
                    continue
                errs.append(str(ex))
                status = 32
        if errs:
            return Res("\n".join(errs) + "\n", status)
        return None

    def cmd_umount(self, args):
        if self.user != "root":
            raise ShellError("umount: only root can unmount filesystems.", 1)
        paths = [a for a in args if not a.startswith("-")]
        if not paths:
            raise ShellError("umount: bad usage", 1)
        for p in paths:
            d = self._dev(p) if (p.startswith("/dev/") or p.startswith("UUID=")) else None
            target = d.mount if d else self.abspath(p)
            if target is None or target not in self.mounts:
                raise ShellError(f"umount: {p}: not mounted.", 32)
            if target == "/":
                raise ShellError("umount: /: target is busy.", 32)
            busy = self.cwd == target or self.cwd.startswith(target + "/") or any(
                (f if isinstance(f, str) else f.get("path", "")).startswith(target + "/")
                for pr in self.procs.values() for f in pr.fds)
            if busy:
                raise ShellError(f"umount: {target}: target is busy.", 32)
            self._detach(target)
        return None

    def cmd_findmnt(self, args):
        rows = ["TARGET           SOURCE      FSTYPE OPTIONS"]
        for m in sorted(self.mounts):
            if args and self.abspath(args[0]) != m:
                continue
            d = self.devs[self.mounts[m]]
            rows.append(f"{m:<17}/dev/{d.name:<6}{d.fstype:<7}rw,relatime")
        return Res("\n".join(rows) + "\n", 0 if len(rows) > 1 else 1)


class KernMixin:
    def init_kern(self):
        self.programs: dict[str, dict] = {}
        self.sysctl = dict(DEFAULT_SYSCTL)
        self.sysctl["kernel.hostname"] = self.host
        self.nofile = [1024, 4096]
        self.perf: dict = {}
        self.kmsg = ["[    0.000000] Linux version 6.8.0-45-generic (buildd@lcy02) #45-Ubuntu SMP",
                     "[    0.412233] Memory: 8020392K/8388084K available",
                     "[    1.902114] EXT4-fs (sda2): mounted filesystem with ordered data mode.",
                     "[    3.120771] e1000: eth0 NIC Link is Up 1000 Mbps Full Duplex"]
        self.cgroups: dict[str, dict] = {}
        self.selinux = "Disabled"
        self._write_raw("/etc/ssh/sshd_config", DEFAULT_SSHD, owner="root")
        self._write_raw("/etc/sysctl.conf", "# /etc/sysctl.conf: kernel settings applied at boot\n", owner="root")
        self._mkdir_raw("/etc/sysctl.d", owner="root")
        self._mkdir_raw("/sys", owner="root")
        self._proc_seen: dict[str, str] = {}

    # ------------------------------------------------------------ /proc and /sys
    def refresh_proc(self):
        proc = self.root.children.get("proc")
        if proc is None:
            return
        # anything written into /proc/sys since the last look becomes a kernel setting
        for path, old in list(self._proc_seen.items()):
            n = self._peek(path)
            if n is not None and n.content != old:
                self.sysctl[path[len("/proc/sys/"):].replace("/", ".")] = n.content.strip()
        kids: dict[str, Node] = {}

        def f(d, name, text, mode=0o444, owner="root"):
            d.children[name] = Node(name, False, mode, owner, owner, text)

        def d(parent, name, owner="root", mode=0o555):
            n = Node(name, True, mode, owner, owner)
            parent.children[name] = n
            return n

        holder = Node("proc", True, 0o555, "root", "root")
        for p in self.procs.values():
            pd = d(holder, str(p.pid), p.user)
            f(pd, "cmdline", p.cmd + "\n")
            state = {"R": "R (running)", "S": "S (sleeping)", "T": "T (stopped)", "Z": "Z (zombie)",
                     "D": "D (disk sleep)"}.get(p.state, p.state)
            f(pd, "status", f"Name:\t{p.name}\nState:\t{state}\nPid:\t{p.pid}\nPPid:\t{p.ppid}\n"
                            f"Uid:\t{0 if p.user == 'root' else 1000}\nVmRSS:\t{int(p.mem * 80000)} kB\nThreads:\t1\n")
            f(pd, "environ", "".join(f"{k}={v}\n" for k, v in p.env.items()), 0o400, p.user)
            f(pd, "limits", "Limit                     Soft Limit           Hard Limit           Units\n"
                            f"Max open files            {p.nofile:<21}{max(p.nofile, 4096):<21}files\n"
                            "Max processes             31437                31437                processes\n")
            f(pd, "cgroup", f"0::{p.cgroup or ('/system.slice/' + p.service + '.service' if p.service else '/user.slice')}\n")
            f(pd, "oom_score_adj", "0\n", 0o644)
            fd = d(pd, "fd", p.user, 0o500)
            tty = "/dev/pts/0" if p.tty.startswith("pts") else "/dev/null"
            for k in (0, 1, 2):
                fd.children[str(k)] = Node(str(k), False, 0o700, p.user, p.user, target=tty)
            n = 3
            for entry in self._expand_fds(p):
                name = entry["path"] + (" (deleted)" if entry.get("deleted") else "")
                fd.children[str(n)] = Node(str(n), False, 0o700, p.user, p.user, target=name)
                n += 1
        holder.children["self"] = Node("self", False, 0o777, "root", "root", target=str(self.shell_pid))
        perf = self.perf or {}
        mem = perf.get("mem_mb") or {}
        total = int(mem.get("total", 7972)) * 1024
        f(holder, "meminfo", f"MemTotal:       {total} kB\nMemFree:        {int(mem.get('free', 3900)) * 1024} kB\n"
                             f"MemAvailable:   {int(mem.get('available', 5500)) * 1024} kB\n"
                             f"SwapTotal:      {int(mem.get('swap_total', 2047)) * 1024} kB\n"
                             f"SwapFree:       {(int(mem.get('swap_total', 2047)) - int(mem.get('swap_used', 0))) * 1024} kB\n")
        cores = int(perf.get("cores", 4))
        f(holder, "cpuinfo", "".join(f"processor\t: {c}\nmodel name\t: Spire Forge CPU @ 3.00GHz\ncpu cores\t: {cores}\n\n"
                                     for c in range(cores)))
        load = perf.get("load", [0.31, 0.24, 0.18])
        f(holder, "loadavg", f"{load[0]:.2f} {load[1]:.2f} {load[2]:.2f} 1/{len(self.procs)} {self.next_pid}\n")
        f(holder, "uptime", "264512.31 1022331.90\n")
        f(holder, "version", "Linux version 6.8.0-45-generic (gcc 13.2.0) #45-Ubuntu SMP PREEMPT_DYNAMIC\n")
        f(holder, "mounts", "".join(f"/dev/{self.devs[v].name} {k} {self.devs[v].fstype} rw,relatime 0 0\n"
                                    for k, v in sorted(self.mounts.items())))
        sysd = d(holder, "sys")
        self._proc_seen = {}
        for key, val in sorted(self.sysctl.items()):
            parts = key.split(".")
            node = sysd
            for part in parts[:-1]:
                node = node.children.get(part) or d(node, part)
            f(node, parts[-1], str(val) + "\n", 0o644)
            self._proc_seen["/proc/sys/" + "/".join(parts)] = str(val) + "\n"
        proc.children = holder.children

    def _peek(self, path: str) -> Node | None:
        node = self.root
        for part in [p for p in path.split("/") if p]:
            if not node.is_dir or part not in node.children:
                return None
            node = node.children[part]
        return node

    def _expand_fds(self, p) -> list[dict]:
        out = []
        for entry in p.fds:
            if isinstance(entry, str):
                out.append({"path": entry})
            elif "many" in entry:
                out += [{"path": entry["path"].replace("#", str(k))} for k in range(int(entry["many"]))]
            else:
                out.append(entry)
        return out

    def _build_sys(self):
        sysn = self._mkdir_raw("/sys", owner="root")
        for i in self.net["ifaces"]:
            base = f"/sys/class/net/{i['name']}"
            self._write_raw(f"{base}/operstate", ("up" if i["up"] else "down") + "\n", owner="root").mode = 0o444
            self._write_raw(f"{base}/address", i["mac"] + "\n", owner="root").mode = 0o444
            self._write_raw(f"{base}/mtu", ("65536" if i["name"] == "lo" else "1500") + "\n", owner="root")
        for dname, dev in self.devs.items():
            if dev.parent is None:
                self._write_raw(f"/sys/block/{dname}/size", f"{dev.size // 512}\n", owner="root").mode = 0o444
        for path, files in self.cgroups.items():
            for k, v in files.items():
                self._write_raw(f"/sys/fs/cgroup{path}/{k}", str(v).rstrip("\n") + "\n", owner="root")
        return sysn

    # ------------------------------------------------------------ fake programs and strace
    def program_for(self, name: str) -> dict | None:
        if not getattr(self, "programs", None):
            return None
        if "/" in name:
            spec = self.programs.get(self.abspath(name))
            return dict(spec, path=self.abspath(name)) if spec else None
        for d in self.vars.get("PATH", "").split(":"):
            path = posixpath.join(d, name) if d else None
            if path and path in self.programs:
                return dict(self.programs[path], path=path)
        return None

    def _trace_program(self, spec: dict, args: list[str]) -> tuple[list[str], bool, str]:
        """(syscall lines, ok, why) for running a fake program, without printing anything."""
        path = spec["path"]
        name = posixpath.basename(path)
        node = self.get(path)
        argv = ", ".join(f'"{a}"' for a in [name] + list(args))
        lines = []
        if node is not None and not self.can(node, "x"):
            lines.append(f'execve("{path}", [{argv}], 0x7ffd4a2c1e08 /* 24 vars */) = -1 EACCES (Permission denied)')
            return lines, False, "exec"
        lines.append(f'execve("{path}", [{argv}], 0x7ffd4a2c1e08 /* 24 vars */) = 0')
        lines.append('openat(AT_FDCWD, "/etc/ld.so.cache", O_RDONLY|O_CLOEXEC) = 3')
        lines.append('openat(AT_FDCWD, "/lib/x86_64-linux-gnu/libc.so.6", O_RDONLY|O_CLOEXEC) = 3')
        fd = 3
        need_fds = int(spec.get("needs_fds", 0))
        if need_fds and self.nofile[0] < need_fds:
            lines.append(f'openat(AT_FDCWD, "/var/lib/{name}/slot{self.nofile[0] - 3}", O_RDONLY) = -1 EMFILE (Too many open files)')
            return lines, False, "emfile"
        for f in spec.get("opens", []) or []:
            n = self.get(f)
            if n is None:
                lines.append(f'openat(AT_FDCWD, "{f}", O_RDONLY) = -1 ENOENT (No such file or directory)')
                return lines, False, f
            if not self.can(n, "r"):
                lines.append(f'openat(AT_FDCWD, "{f}", O_RDONLY) = -1 EACCES (Permission denied)')
                return lines, False, f
            for need in spec.get("needs_text", {}).get(f, []) if isinstance(spec.get("needs_text"), dict) else []:
                if need not in n.content:
                    lines.append(f'openat(AT_FDCWD, "{f}", O_RDONLY) = {fd}')
                    lines.append(f'read({fd}, "{n.content[:24].encode("unicode_escape").decode()}"..., 4096) = {len(n.content)}')
                    return lines, False, "config"
            lines += [f'openat(AT_FDCWD, "{f}", O_RDONLY) = {fd}',
                      f'read({fd}, "{n.content[:24].encode("unicode_escape").decode()}"..., 4096) = {len(n.content)}',
                      f"close({fd}) = 0"]
        for f in spec.get("writes", []) or []:
            n = self.get(f)
            parent, _ = self._parent(f)
            flag = "O_WRONLY|O_CREAT|O_APPEND, 0644"
            if parent is None:
                lines.append(f'openat(AT_FDCWD, "{f}", {flag}) = -1 ENOENT (No such file or directory)')
                return lines, False, f
            if (n is not None and not self.can(n, "w")) or (n is None and not self.can(parent, "w")):
                lines.append(f'openat(AT_FDCWD, "{f}", {flag}) = -1 EACCES (Permission denied)')
                return lines, False, f
            lines.append(f'openat(AT_FDCWD, "{f}", {flag}) = {fd}')
        if spec.get("binds"):
            port = int(spec["binds"])
            lines.append("socket(AF_INET, SOCK_STREAM|SOCK_CLOEXEC, IPPROTO_IP) = 4")
            res = "0"
            if port < 1024 and self.user != "root":
                res = "-1 EACCES (Permission denied)"
            elif any(int(l["port"]) == port for l in self._listeners()):
                res = "-1 EADDRINUSE (Address already in use)"
            lines.append(f'bind(4, {{sa_family=AF_INET, sin_port=htons({port}), sin_addr=inet_addr("0.0.0.0")}}, 16) = {res}')
            if res != "0":
                return lines, False, "bind"
            lines.append("listen(4, 4096) = 0")
        if spec.get("connects"):
            host, _, port = str(spec["connects"]).rpartition(":")
            port = int(port)
            lines.append('openat(AT_FDCWD, "/etc/hosts", O_RDONLY|O_CLOEXEC) = 3')
            ip, _, err = self._connect(host, port, "prog")
            if err == "resolve":
                lines.append('connect(5, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("10.0.0.1")}, 16) = 0')
                lines.append(f'recvfrom(5, "...NXDOMAIN {host}"..., 2048, 0, NULL, NULL) = 41')
                return lines, False, "resolve"
            lines.append("socket(AF_INET, SOCK_STREAM, IPPROTO_TCP) = 5")
            res = {None: "0", "refused": "-1 ECONNREFUSED (Connection refused)", "timeout": "-1 ETIMEDOUT (Connection timed out)",
                   "unreachable": "-1 ENETUNREACH (Network is unreachable)", "local": "-1 ECONNREFUSED (Connection refused)"}[err]
            lines.append(f'connect(5, {{sa_family=AF_INET, sin_port=htons({port}), sin_addr=inet_addr("{ip}")}}, 16) = {res}')
            if err:
                return lines, False, "connect"
        return lines, True, ""

    def run_program(self, spec: dict, args: list[str]):
        lines, ok, why = self._trace_program(spec, args)
        name = posixpath.basename(spec["path"])
        trace = getattr(self, "_strace", None)
        if trace is not None:
            trace += lines
        if why == "exec":
            raise ShellError(f"bash: {spec['path']}: Permission denied", 126)
        if not ok:
            if trace is not None:
                trace += [f'write(2, "{spec.get("fail", name + ": failed to start")}\\n", {len(spec.get("fail", "")) + 1}) = {len(spec.get("fail", "")) + 1}',
                          "exit_group(1)                           = ?", "+++ exited with 1 +++"]
            return Res(spec.get("fail", f"{name}: failed to start") + "\n", 1)
        if spec.get("daemon"):
            p = self.add_proc(f"{spec['path']} " + " ".join(args), self.user)
            if spec.get("binds"):
                self.net["listen"].append({"port": int(spec["binds"]), "proc": name, "pid": p.pid, "addr": "0.0.0.0"})
        for f in spec.get("writes", []) or []:
            n = self.get(f)
            line = spec.get("log_line", f"{name}: started")
            if n is None:
                self._write_raw(f, line + "\n")
            else:
                n.content += line + "\n"
        if trace is not None:
            trace += ["exit_group(0)                           = ?", "+++ exited with 0 +++"]
        return spec.get("ok", f"{name}: started")

    def cmd_strace(self, args):
        filt, count, outfile, pid = None, False, None, None
        i = 0
        while i < len(args) and args[i].startswith("-"):
            a = args[i]
            if a == "-e" and i + 1 < len(args):
                filt = args[i + 1]
                i += 2
                continue
            if a.startswith("-e"):
                filt = a[2:]
            elif a == "-o" and i + 1 < len(args):
                outfile = args[i + 1]
                i += 2
                continue
            elif a == "-p" and i + 1 < len(args):
                pid = args[i + 1]
                i += 2
                continue
            elif a == "-c":
                count = True
            i += 1
        cmd = args[i:]
        if pid is not None:
            p = self.procs.get(int(pid)) if pid.isdigit() else None
            if p is None:
                raise ShellError(f"strace: attach: ptrace(PTRACE_SEIZE, {pid}): No such process", 1)
            if self.user != "root" and p.user != self.user:
                raise ShellError(f"strace: attach: ptrace(PTRACE_SEIZE, {pid}): Operation not permitted", 1)
            body = p.trace or ["epoll_wait(4, [], 512, 1000)             = 0", "epoll_wait(4, [], 512, 1000)             = 0"]
            self.err.write(f"strace: Process {pid} attached\n" + "\n".join(self._filter_trace(body, filt))
                           + f"\n^Cstrace: Process {pid} detached\n")
            return None
        if not cmd:
            raise ShellError("strace: must have PROG [ARGS] or -p PID", 1)
        self._strace = []
        sink = Sink()
        prev = self.out
        self.out = sink
        try:
            prog = self.program_for(cmd[0])
            if prog is None:
                self._strace.append(f'execve("/usr/bin/{cmd[0]}", [{", ".join(chr(34) + a + chr(34) for a in cmd)}], 0x7ffd4a2c1e08 /* 24 vars */) = 0')
                for a in cmd[1:]:
                    if a.startswith("-"):
                        continue
                    n = self.get(a)
                    if n is None and ("/" in a or "." in a):
                        self._strace.append(f'openat(AT_FDCWD, "{a}", O_RDONLY) = -1 ENOENT (No such file or directory)')
                    elif n is not None and not n.is_dir and not self.can(n, "r"):
                        self._strace.append(f'openat(AT_FDCWD, "{a}", O_RDONLY) = -1 EACCES (Permission denied)')
                    elif n is not None:
                        self._strace.append(f'openat(AT_FDCWD, "{a}", O_RDONLY{"|O_DIRECTORY" if n.is_dir else ""}) = 3')
                status = self.run_argv(cmd)
                text = sink.text()
                if text:
                    snippet = text[:28].encode("unicode_escape").decode()
                    self._strace.append(f'write(1, "{snippet}"{"..." if len(text) > 28 else ""}, {len(text)}) = {len(text)}')
                self._strace += [f"exit_group({status})                           = ?", f"+++ exited with {status} +++"]
            else:
                status = self.run_argv(cmd)
        finally:
            self.out = prev
            lines, self._strace = self._strace, None
        lines = self._filter_trace(lines, filt)
        if count:
            calls: dict[str, list[int]] = {}
            for ln in lines:
                m = re.match(r"(\w+)\(", ln)
                if m:
                    c = calls.setdefault(m.group(1), [0, 0])
                    c[0] += 1
                    c[1] += " = -1 " in ln
            table = ["% time     seconds  usecs/call     calls    errors syscall",
                     "------ ----------- ----------- --------- --------- ----------------"]
            for name, (n, e) in sorted(calls.items(), key=lambda kv: -kv[1][0]):
                table.append(f"{100 / len(calls):6.2f}    0.000{n:03d}          {n * 3:>2} {n:>9} {e or '':>9} {name}")
            lines = table
        text = "\n".join(lines) + "\n"
        if outfile:
            self._write_raw(self.abspath(outfile), text)
        else:
            self.err.write(text)
        self.out.write(sink.text())
        return Res("", status)

    @staticmethod
    def _filter_trace(lines, filt):
        if not filt:
            return lines
        filt = filt.split("=", 1)[-1]
        groups = {"file": ("openat", "open", "stat", "access", "execve", "readlink", "unlink"),
                  "network": ("socket", "connect", "bind", "listen", "accept", "sendto", "recvfrom"),
                  "process": ("execve", "clone", "exit_group", "wait4")}
        names = set()
        for f in filt.split(","):
            names |= set(groups.get(f.lstrip("%"), (f,)))
        return [ln for ln in lines if re.match(r"(\w+)\(", ln) and re.match(r"(\w+)\(", ln).group(1) in names
                or ln.startswith("+++")]

    # ------------------------------------------------------------ lsof
    def cmd_lsof(self, args):
        pid = user = port = path = None
        deleted = net = False
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-p" and i + 1 < len(args):
                pid = int(args[i + 1])
                i += 2
                continue
            if a == "-u" and i + 1 < len(args):
                user = args[i + 1]
                i += 2
                continue
            if a == "-i":
                net = True
                if i + 1 < len(args) and args[i + 1].startswith(":"):
                    port = int(args[i + 1][1:])
                    i += 2
                    continue
            elif a.startswith("-i:"):
                net, port = True, int(a[3:])
            elif a == "+L1":
                deleted = True
            elif not a.startswith("-") and not a.startswith("+"):
                path = self.abspath(a)
            i += 1
        rows = [f"{'COMMAND':<10}{'PID':>6} {'USER':<8}{'FD':>5} {'TYPE':<5}{'DEVICE':>7} {'SIZE/OFF':>10} {'NODE':>8} NAME"]
        visible = [p for p in sorted(self.procs.values(), key=lambda p: p.pid)
                   if self.user == "root" or p.user == self.user]
        if net:
            for l in self._listeners():
                if port is not None and int(l["port"]) != port:
                    continue
                p = self.procs.get(l.get("pid"))
                owner = p.user if p else "root"
                if self.user != "root" and owner != self.user:
                    continue
                rows.append(f"{l.get('proc', '?'):<10}{l.get('pid', 0):>6} {owner:<8}{'3u':>5} {'IPv4':<5}{'0x1f3':>7} {'0t0':>10} "
                            f"{'TCP':>8} *:{l['port']} (LISTEN)")
            return Res("\n".join(rows) + "\n", 0 if len(rows) > 1 else 1)
        for p in visible:
            if pid is not None and p.pid != pid:
                continue
            if user is not None and p.user != user:
                continue
            for n, f in enumerate(self._expand_fds(p), 3):
                name = f["path"]
                if deleted and not f.get("deleted"):
                    continue
                if path is not None and not (name == path or name.startswith(path.rstrip("/") + "/")):
                    continue
                node = self.get(name)
                size = parse_size(f.get("size", node.size if node else 0))
                ino = self.inode(node) if node else 131000 + n
                rows.append(f"{p.name[:9]:<10}{p.pid:>6} {p.user:<8}{str(n) + f.get('mode', 'r'):>5} {'REG':<5}{'8,2':>7} "
                            f"{size:>10} {(0 if f.get('deleted') else ino):>8} {name}" + (" (deleted)" if f.get("deleted") else ""))
        return Res("\n".join(rows) + "\n" if len(rows) > 1 else "", 0 if len(rows) > 1 else 1)

    # ------------------------------------------------------------ sysctl and ulimit
    def cmd_sysctl(self, args):
        self.refresh_proc()
        if not args or args == ["-a"]:
            return "\n".join(f"{k} = {v}" for k, v in sorted(self.sysctl.items()))
        if args[0] in ("-p", "--load", "--system"):
            if self.user != "root":
                raise ShellError("sysctl: permission denied on key", 1)
            files = []
            if args[0] == "--system":
                d = self.get("/etc/sysctl.d")
                files = [f"/etc/sysctl.d/{k}" for k in sorted(d.children) if k.endswith(".conf")] if d else []
                files.append("/etc/sysctl.conf")
            else:
                files = [args[1] if len(args) > 1 else "/etc/sysctl.conf"]
            out = []
            for f in files:
                n = self.get(f)
                if n is None:
                    raise ShellError(f"sysctl: cannot open \"{f}\": No such file or directory", 1)
                if args[0] == "--system":
                    out.append(f"* Applying {f} ...")
                for line in n.content.splitlines():
                    line = line.split("#")[0].strip()
                    if "=" in line:
                        k, v = (x.strip() for x in line.split("=", 1))
                        if k not in self.sysctl:
                            raise ShellError(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory", 255)
                        self.sysctl[k] = v
                        out.append(f"{k} = {v}")
            return "\n".join(out)
        write = "-w" in args
        words = [a for a in args if a not in ("-w", "-n", "-q")]
        out = []
        for w in words:
            if "=" in w:
                k, v = (x.strip() for x in w.split("=", 1))
                if k not in self.sysctl:
                    raise ShellError(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory", 255)
                if self.user != "root":
                    raise ShellError(f"sysctl: permission denied on key \"{k}\"", 1)
                self.sysctl[k] = v
                out.append(f"{k} = {v}")
            else:
                if w not in self.sysctl:
                    raise ShellError(f"sysctl: cannot stat /proc/sys/{w.replace('.', '/')}: No such file or directory", 255)
                out.append(self.sysctl[w] if "-n" in args else f"{w} = {self.sysctl[w]}")
        if write and not out:
            raise ShellError("sysctl: -w needs KEY=VALUE", 1)
        return "\n".join(out)

    def cmd_ulimit(self, args):
        hard = "-H" in args or any(a.startswith("-H") and "n" in a for a in args)
        if "-a" in args:
            return (f"core file size              (blocks, -c) 0\nmax user processes              (-u) 31437\n"
                    f"open files                      (-n) {self.nofile[0]}\nstack size              (kbytes, -s) 8192")
        nums = [a for a in args if a.isdigit() or a == "unlimited"]
        if not nums:
            return str(self.nofile[1] if hard else self.nofile[0])
        want = 10 ** 9 if nums[0] == "unlimited" else int(nums[0])
        if want > self.nofile[1] and self.user != "root":
            raise ShellError("bash: ulimit: open files: cannot modify limit: Operation not permitted", 1)
        if hard:
            self.nofile[1] = want
            self.nofile[0] = min(self.nofile[0], want)
        else:
            self.nofile[0] = want
        return None

    # ------------------------------------------------------------ performance
    def cmd_free(self, args):
        mem = (self.perf or {}).get("mem_mb")
        if not mem:
            return super().cmd_free(args)
        h = "-h" in args
        fmt = (lambda mb: f"{mb / 1024:.1f}Gi" if mb >= 1024 else f"{mb}Mi") if h else (lambda mb: str(mb))
        t, u, f_ = int(mem["total"]), int(mem["used"]), int(mem["free"])
        bc, av = int(mem.get("buff_cache", t - u - f_)), int(mem.get("available", f_ + int(mem.get("buff_cache", 0))))
        st, su = int(mem.get("swap_total", 2047)), int(mem.get("swap_used", 0))
        return (f"{'':15}{'total':>12}{'used':>12}{'free':>12}{'shared':>12}{'buff/cache':>12}{'available':>12}\n"
                f"{'Mem:':15}{fmt(t):>12}{fmt(u):>12}{fmt(f_):>12}{fmt(12):>12}{fmt(bc):>12}{fmt(av):>12}\n"
                f"{'Swap:':15}{fmt(st):>12}{fmt(su):>12}{fmt(st - su):>12}")

    def cmd_uptime(self, args):
        load = (self.perf or {}).get("load")
        if not load:
            return super().cmd_uptime(args)
        return f" 09:30:00 up 3 days,  2 users,  load average: {load[0]:.2f}, {load[1]:.2f}, {load[2]:.2f}"

    def cmd_vmstat(self, args):
        nums = [int(a) for a in args if a.isdigit()]
        count = nums[1] if len(nums) > 1 else (1 if not nums else 3)
        v = {"r": 1, "b": 0, "swpd": 0, "free": 3900000, "buff": 120000, "cache": 1900000, "si": 0, "so": 0, "bi": 6,
             "bo": 24, "in": 310, "cs": 620, "us": 4, "sy": 2, "id": 93, "wa": 1, "st": 0}
        v.update((self.perf or {}).get("vm") or {})
        out = ["procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----",
               " r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st"]
        for k in range(count):
            j = 1 + ((k * 3) % 3 - 1) * 0.05 if k else 1
            out.append(f"{round(v['r'] * j):>2} {round(v['b'] * j):>2} {v['swpd']:>6} {v['free']:>6} {v['buff']:>6} {v['cache']:>6} "
                       f"{round(v['si'] * j):>4} {round(v['so'] * j):>4} {round(v['bi'] * j):>5} {round(v['bo'] * j):>5} "
                       f"{v['in']:>4} {v['cs']:>4} {v['us']:>2} {v['sy']:>2} {v['id']:>2} {v['wa']:>2} {v['st']:>2}")
        return "\n".join(out)

    def cmd_iostat(self, args):
        perf = self.perf or {}
        vm = {"us": 4, "sy": 2, "wa": 1, "id": 93, "st": 0, **(perf.get("vm") or {})}
        disks = perf.get("disks") or {"sda": {"r/s": 2.1, "w/s": 5.4, "rkB/s": 40.2, "wkB/s": 120.8, "r_await": 0.4,
                                              "w_await": 1.1, "aqu-sz": 0.01, "%util": 1.3}}
        out = ["Linux 6.8.0-45-generic (" + self.host + ")\t12/17/2026\t_x86_64_\t(" + str(perf.get("cores", 4)) + " CPU)", "",
               "avg-cpu:  %user   %nice %system %iowait  %steal   %idle",
               f"          {vm['us']:>5.2f}    0.00 {vm['sy']:>7.2f} {vm['wa']:>7.2f} {vm['st']:>7.2f} {vm['id']:>7.2f}", ""]
        if "-x" in args:
            out.append("Device            r/s     w/s     rkB/s     wkB/s r_await w_await aqu-sz  %util")
            for name, d in disks.items():
                out.append(f"{name:<12}{d['r/s']:>8.2f}{d['w/s']:>8.2f}{d['rkB/s']:>10.2f}{d['wkB/s']:>10.2f}"
                           f"{d['r_await']:>8.2f}{d['w_await']:>8.2f}{d['aqu-sz']:>7.2f}{d['%util']:>7.2f}")
        else:
            out.append("Device             tps    kB_read/s    kB_wrtn/s")
            for name, d in disks.items():
                out.append(f"{name:<12}{d['r/s'] + d['w/s']:>10.2f}{d['rkB/s']:>13.2f}{d['wkB/s']:>13.2f}")
        return "\n".join(out)

    def cmd_dmesg(self, args):
        lines = list(self.kmsg)
        if "-l" in args or any(a.startswith("--level") for a in args):
            lines = [ln for ln in lines if re.search(r"error|Out of memory|Killed|oom|fail|I/O|segfault", ln, re.I)]
        return "\n".join(lines)

    def cmd_lsns(self, args):
        rows = [f"{'NS':>10} {'TYPE':<7}{'NPROCS':>6} {'PID':>6} {'USER':<7}COMMAND"]
        types = ["cgroup", "ipc", "mnt", "net", "pid", "user", "uts"]
        want = args[args.index("-t") + 1] if "-t" in args else None
        for k, t in enumerate(types):
            if want and t != want:
                continue
            rows.append(f"{4026531835 + k:>10} {t:<7}{len(self.procs):>6} {1:>6} {'root':<7}/sbin/init")
        for p in sorted(self.procs.values(), key=lambda p: p.pid):
            if p.cgroup.startswith("/docker") or p.cgroup.startswith("/kubepods"):
                for k, t in enumerate(["mnt", "uts", "ipc", "pid", "net"]):
                    if want and t != want:
                        continue
                    rows.append(f"{4026532200 + p.pid % 97 * 8 + k:>10} {t:<7}{1:>6} {p.pid:>6} {p.user:<7}{p.cmd}")
        return "\n".join(rows)

    def cmd_getenforce(self, args):
        return self.selinux

    def cmd_sestatus(self, args):
        if self.selinux == "Disabled":
            return "SELinux status:                 disabled"
        return (f"SELinux status:                 enabled\nLoaded policy name:             targeted\n"
                f"Current mode:                   {self.selinux.lower()}\nMode from config file:          enforcing")

    def cmd_aa_status(self, args):
        return ("apparmor module is loaded.\n38 profiles are loaded.\n36 profiles are in enforce mode.\n"
                "   /usr/sbin/sshd\n   /usr/sbin/nginx\n2 profiles are in complain mode.\n   /usr/local/bin/lanternd")

    def cmd_sshd(self, args):
        if self.user != "root":
            raise ShellError("sshd: here, run it as root: sudo sshd -t", 1)
        n = self.get("/etc/ssh/sshd_config")
        eff, errors = sshd_effective(n.content if n else "")
        if errors:
            return Res("\n".join(errors) + "\n" + "/etc/ssh/sshd_config: terminating, "
                       f"{len(errors)} bad configuration options\n", 255)
        if "-T" in args:
            defaults = {"port": "22", "permitrootlogin": "prohibit-password", "passwordauthentication": "yes",
                        "pubkeyauthentication": "yes", "x11forwarding": "no", "maxauthtries": "6"}
            merged = {**defaults, **{k: v.lower() for k, v in eff.items()}}
            return "\n".join(f"{k} {v}" for k, v in sorted(merged.items()))
        return None


setattr(StoreMixin, "cmd_mkfs.ext4", lambda self, args: self._mkfs("ext4", args))
setattr(StoreMixin, "cmd_mkfs.xfs", lambda self, args: self._mkfs("xfs", args))
setattr(StoreMixin, "cmd_mkfs.vfat", lambda self, args: self._mkfs("vfat", args))


# ---------------------------------------------------------------- setup and check
def setup_m5(fs, setup: dict) -> None:
    from .shellnet import setup_net
    if setup.get("net"):
        setup_net(fs, setup["net"])
    st = setup.get("storage") or {}
    root = st.get("root") or {}
    r = fs.devs["sda2"]
    if "size" in root:
        r.size = parse_size(root["size"])
    if "used" in root:
        r.base_used = parse_size(root["used"])
    if "inodes" in root:
        r.inodes = int(root["inodes"])
    if "inodes_used" in root:
        r.base_inodes = int(root["inodes_used"])
    letter = ord("b")
    for dname, dspec in (st.get("disks") or {}).items():
        dspec = dspec or {}
        major = 8 * (ord(dname[-1]) - ord("a")) if dname.startswith("sd") else 252
        fs.devs[dname] = Dev(dname, parse_size(dspec.get("size", "10G")), dspec.get("kind", "disk"), None,
                             dspec.get("fstype"), major=f"{8 if dname.startswith('sd') else 252}:{major}")
        fs._write_raw(f"/dev/{dname}", "", owner="root").mode = 0o660
        for k, (pname, pspec) in enumerate((dspec.get("parts") or {}).items(), 1):
            pspec = pspec or {}
            d = Dev(pname, parse_size(pspec.get("size", dspec.get("size", "10G"))), pspec.get("kind", "part"), dname,
                    pspec.get("fstype"), str(pspec.get("uuid", "")), str(pspec.get("label", "")),
                    parse_size(pspec.get("used", "20M")), int(pspec.get("inodes", 0)), int(pspec.get("inodes_used", 11)),
                    major=f"8:{major + k}")
            if d.fstype:
                n = sum(map(ord, pname + d.fstype + d.label))
                d.uuid = d.uuid or f"{n * 7919 % 99999999:08x}-{n % 9999:04x}-4{n % 999:03x}-8{n % 777:03x}-{n * 104729 % 999999999999:012x}"
                d.tree = Node("/", True, 0o755, "root", "root")
                d.tree.children["lost+found"] = Node("lost+found", True, 0o700, "root", "root")
                for path, content in (pspec.get("files") or {}).items():
                    node = d.tree
                    parts = [x for x in path.split("/") if x]
                    for part in parts[:-1]:
                        node = node.children.setdefault(part, Node(part, True, 0o755, "root", "root"))
                    node.children[parts[-1]] = Node(parts[-1], False, 0o644, "root", "root", str(content))
            fs.devs[pname] = d
            fs._write_raw(f"/dev/{pname}", "", owner="root").mode = 0o660
        letter += 1
    for path, dev in (st.get("mounted") or {}).items():
        fs._attach(dev, path)
    if st.get("fstab"):
        fs._write_raw("/etc/fstab", str(st["fstab"]), owner="root")
    for path, size in (setup.get("sizes") or {}).items():
        n = fs.get(path) or fs._write_raw(path, "")
        n.bulk = parse_size(size)
    for path, count in (setup.get("many") or {}).items():
        d = fs._mkdir_raw(path)
        for k in range(int(count)):
            name = f"tile_{k:05d}"
            d.children[name] = Node(name, False, 0o644, d.owner, d.owner, "")
    for path, target in (setup.get("links") or {}).items():
        parent, name = fs._parent(path)
        if parent is None:
            parent = fs._mkdir_raw(posixpath.dirname(fs.abspath(path)))
        parent.children[name] = Node(name, False, 0o777, fs.user, fs.user, target=str(target))
    for path, existing in (setup.get("hardlinks") or {}).items():
        parent, name = fs._parent(path)
        parent.children[name] = fs.get(existing)
    for path, spec in (setup.get("programs") or {}).items():
        spec = dict(spec or {})
        fs.programs[fs.abspath(path)] = spec
        node = fs._write_raw(path, "\x7fELF (a compiled program)\n", owner=spec.get("owner", "root"))
        node.mode = int(str(spec.get("mode", "755")), 8)
    fs.sysctl.update({k: str(v) for k, v in (setup.get("sysctl") or {}).items()})
    if setup.get("ulimit"):
        fs.nofile = [int(setup["ulimit"].get("soft", 1024)), int(setup["ulimit"].get("hard", 4096))]
    if setup.get("perf"):
        fs.perf = dict(setup["perf"])
    fs.kmsg += [str(x) for x in setup.get("dmesg", []) or []]
    fs.cgroups.update({k: dict(v) for k, v in (setup.get("cgroups") or {}).items()})
    if setup.get("selinux"):
        fs.selinux = str(setup["selinux"])
    if setup.get("sshd_config"):
        fs._write_raw("/etc/ssh/sshd_config", str(setup["sshd_config"]), owner="root")
    for name, spec in (setup.get("services") or {}).items():
        if spec and spec.get("port"):
            fs.net["listen"].append({"port": int(spec["port"]), "service": name, "addr": spec.get("addr", "0.0.0.0")})
        if spec and spec.get("fds") and fs.services.get(name) and fs.services[name].pid:
            fs.procs[fs.services[name].pid].fds = [dict(f) if isinstance(f, dict) else f for f in spec["fds"]]
    fs._build_sys()


def check_m5(fs, spec: dict) -> tuple[bool, str]:
    from .shellnet import check_net
    for path, dev in (spec.get("mounted") or {}).items():
        got = fs.mounts.get(fs.abspath(path))
        if got != dev:
            return False, f"{path} isn't mounted." if got is None else f"{path} has /dev/{got} mounted, not /dev/{dev}."
    for path in spec.get("unmounted", []) or []:
        if fs.abspath(path) in fs.mounts:
            return False, f"{path} is still mounted."
    for path, want in (spec.get("fstab") or {}).items():
        entry = next((e for e in fs._fstab_entries() if len(e) >= 2 and e[1] == path), None)
        if entry is None:
            return False, f"/etc/fstab has no line for {path}."
        if len(entry) != 6 or not entry[4].isdigit() or not entry[5].isdigit():
            return False, f"The {path} line needs six fields: device, mount point, type, options, dump, pass."
        d = fs._dev(entry[0])
        if d is None or (want.get("device") and d.name != want["device"]):
            return False, f"The {path} line points at a device that isn't the right one."
        if want.get("by_uuid") and not entry[0].startswith("UUID="):
            return False, "Name the device by UUID= (device names like /dev/sdb1 can change between boots)."
        if d.fstype and entry[2] not in (d.fstype, "auto"):
            return False, f"The {path} line says {entry[2]}, but the filesystem is {d.fstype}."
        for opt in want.get("options", []) or []:
            if opt not in entry[3].split(","):
                return False, f"The {path} line is missing the {opt} option."
    for path, pct in (spec.get("df_below") or {}).items():
        m = fs.mount_of(path)
        size, used, _, _ = fs.usage(m)
        if 100 * used / size >= pct:
            return False, f"{m} is still {math.ceil(100 * used / size)}% full."
    for path, pct in (spec.get("inodes_below") or {}).items():
        m = fs.mount_of(path)
        _, _, inodes, iused = fs.usage(m)
        if 100 * iused / inodes >= pct:
            return False, f"{m} still has {math.ceil(100 * iused / inodes)}% of its inodes in use."
    for path, target in (spec.get("symlink") or {}).items():
        n = fs.lget(path)
        if n is None or not n.target:
            return False, f"{path} isn't a symbolic link."
        if target and n.target.rstrip("/") != str(target).rstrip("/") and fs.get(path) is not fs.get(target):
            return False, f"{path} points at {n.target}."
    for a, b in spec.get("hardlink", []) or []:
        na, nb = fs.lget(a), fs.lget(b)
        if na is None or nb is None or na is not nb or na.target:
            return False, f"{a} and {b} aren't hard links to the same file."
    for dev, fstype in (spec.get("fstype") or {}).items():
        if fs.devs.get(dev) is None or fs.devs[dev].fstype != fstype:
            return False, f"/dev/{dev} has no {fstype} filesystem."
    if spec.get("sysctl"):
        fs.refresh_proc()
    for k, v in (spec.get("sysctl") or {}).items():
        if fs.sysctl.get(k) != str(v):
            return False, f"{k} is {fs.sysctl.get(k)}."
    for k, v in (spec.get("sysctl_persist") or {}).items():
        files = ["/etc/sysctl.conf"] + [f"/etc/sysctl.d/{n}" for n in (fs.get("/etc/sysctl.d").children
                                                                        if fs.get("/etc/sysctl.d") else {})]
        found = False
        for f in files:
            n = fs.get(f)
            if n is None or (f.startswith("/etc/sysctl.d/") and not f.endswith(".conf")):
                continue
            for line in n.content.splitlines():
                line = line.split("#")[0]
                if "=" in line and line.split("=")[0].strip() == k and line.split("=", 1)[1].strip() == str(v):
                    found = True
        if not found:
            return False, f"Nothing in /etc/sysctl.conf or /etc/sysctl.d/*.conf sets {k} = {v} for the next boot."
    if "nofile" in spec and fs.nofile[0] < int(spec["nofile"]):
        return False, f"The open-files limit is still {fs.nofile[0]}."
    for path, want in (spec.get("sshd") or {}).items():
        pass
    if spec.get("sshd_effective"):
        n = fs.get("/etc/ssh/sshd_config")
        eff, errors = sshd_effective(n.content if n else "")
        if errors:
            return False, errors[0]
        for k, v in spec["sshd_effective"].items():
            if eff.get(k.lower(), "").lower() != str(v).lower():
                return False, f"sshd would use {k} {eff.get(k.lower(), '(default)')}."
    return check_net(fs, spec)
