"""Offline Linux runner for disposable, caller-owned trial directories.

Only /app is persistent. Use relative paths, and treat everything left there
(including symlinks) as untrusted. Limits on file size apply per file.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

_TIMEOUT = 6
_OUTPUT = 65536


def run(folder, argv, *, http=False):
    """Return status, stdout and stderr. No fallback to unsandboxed execution."""
    folder = Path(folder).resolve(strict=True)
    if not folder.is_dir() or folder == folder.parent:
        raise ValueError('expected a disposable directory')
    cmd = ['/usr/bin/unshare', '--user', '--map-current-user', '--net',
           '--keep-caps', sys.executable, '-IBS', str(Path(__file__).resolve()),
           str(folder), 'http' if http else 'offline', *argv]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            status = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=err, timeout=_TIMEOUT, env={}).returncode
        except subprocess.TimeoutExpired:
            return 124, '', 'Trial timed out'
        except OSError as exc:
            return 125, '', str(exc)[:_OUTPUT]
        stdout, stderr = (os.pread(f.fileno(), _OUTPUT, 0).decode('utf-8', 'replace')
                          for f in (out, err))
        if status and stderr.startswith(('unshare:', 'bwrap:')):
            status = 125
        return status, stdout, stderr


def _filter(http):
    """Export a default-deny syscall filter for bubblewrap's final exec."""
    import ctypes as c

    class Compare(c.Structure):
        _fields_ = [('arg', c.c_uint), ('op', c.c_int),
                    ('a', c.c_uint64), ('b', c.c_uint64)]

    lib = c.CDLL('libseccomp.so.2')
    lib.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(lib.seccomp_init(0x00050001))  # EPERM
    if not ctx:
        raise RuntimeError('seccomp unavailable')

    def permit(name, condition=None, action=0x7fff0000):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        rule = c.byref(condition) if condition else None
        if number < 0 or lib.seccomp_rule_add_array(
                ctx, action, number, int(bool(condition)), rule):
            raise RuntimeError(f'cannot configure {name}')

    for name in """
        read write readv writev pread64 pwrite64 lseek close dup dup2 dup3
        fstat stat lstat newfstatat statx statfs fstatfs openat access faccessat
        fcntl flock fsync fdatasync truncate ftruncate getdents64 getcwd chdir
        mkdir mkdirat link linkat unlink unlinkat rmdir rename renameat renameat2 utimensat
        readlink readlinkat chmod fchmod fchmodat umask
        brk mmap munmap mprotect madvise mremap msync
        execve wait4 waitid exit exit_group arch_prctl set_tid_address set_robust_list rseq
        rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack futex
        getpid gettid getppid getuid geteuid getgid getegid getgroups
        clock_gettime clock_nanosleep nanosleep gettimeofday getrusage times
        getrandom uname sysinfo prlimit64 sched_getaffinity sched_yield
        poll ppoll select pselect6 epoll_create1 epoll_ctl epoll_wait
    """.split():
        permit(name)
    permit('ioctl', Compare(1, 4, 0x5451, 0))  # FIOCLEX for Python script files
    if http:
        # Only IPv4 in the new network namespace, whose sole interface is lo.
        permit('ioctl', Compare(1, 4, 0x5421, 0))  # FIONBIO for socket timeouts
        permit('socket', Compare(0, 4, 2, 0))  # SCMP_CMP_EQ, AF_INET
        for name in ('bind listen connect accept accept4 getpeername getsockname '
                     'setsockopt getsockopt sendto recvfrom shutdown').split():
            permit(name)
        # Let libc fall back from clone3 to clone, permitting threads only.
        permit('clone3', action=0x00050026)  # ENOSYS
        permit('clone', Compare(0, 7, 0x10000, 0x10000))  # CLONE_THREAD
    fd = os.memfd_create('trial-filter', 0)
    if lib.seccomp_export_bpf(ctx, fd):
        raise RuntimeError('cannot export seccomp filter')
    os.lseek(fd, 0, os.SEEK_SET)
    return str(fd)


def _launch(folder, mode, *argv):
    # This trusted bootstrap runs with -I in freshly created user/net namespaces.
    import ctypes
    import fcntl
    import resource
    import socket
    import struct
    import sysconfig

    http = mode == 'http'
    if http:
        with socket.socket() as sock:
            # SIOCSIFFLAGS / IFF_UP. No NETLINK_ROUTE socket required.
            fcntl.ioctl(sock, 0x8914, struct.pack('16sh', b'lo', 1))
    # Drop the private namespace's ambient capabilities before exec.
    if ctypes.CDLL(None).prctl(47, 4, 0, 0, 0):
        raise RuntimeError('could not clear ambient capabilities')
    for kind, limit in ((resource.RLIMIT_AS, 256 << 20),
                        (resource.RLIMIT_CPU, 4), (resource.RLIMIT_NOFILE, 64),
                        (resource.RLIMIT_FSIZE, 2 << 20), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (limit, limit))
    stdlib = Path(sysconfig.get_path('stdlib'))
    lib = '/lib/' + sys.implementation._multiarch
    target = '/python/lib/' + stdlib.name
    cmd = ['/usr/bin/bwrap', '--unshare-user', '--disable-userns',
           '--unshare-pid', '--unshare-ipc', '--unshare-uts', '--cap-drop', 'ALL',
           '--die-with-parent', '--new-session', '--clearenv',
           '--ro-bind', lib, lib, '--ro-bind', '/lib64', '/lib64',
           '--ro-bind', sys.executable, '/python/bin/python3',
           '--ro-bind', str(stdlib), target]
    for package_dir in ('site-packages', 'dist-packages'):
        if (stdlib / package_dir).is_dir():
            mask = target + '/' + package_dir
            cmd += ['--tmpfs', mask, '--remount-ro', mask]
    cmd += ['--bind', folder, '/app', '--chdir', '/app', '--remount-ro', '/',
            '--seccomp', _filter(http), '/python/bin/python3', '-BS', *argv]
    os.execv(cmd[0], cmd)


if __name__ == '__main__':
    try:
        _launch(*sys.argv[1:])
    except Exception as exc:
        print(f'Trial isolation failed: {exc}', file=sys.stderr)
        sys.exit(125)
