"""Synthetic files only. Linux owner and ACL fixtures are injected on real fds."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import bian_providers as providers
import bian_runtime


# Independent Linux UAPI fixture: root:r--, user:2001:r--, group:---,
# mask:r--, other:---. This does not exercise a kernel ACL or systemd.
SERVICE = 2001
ACCESS = bytes.fromhex("02000000 01000400 ffffffff 02000400 d1070000 "
                       "04000000 ffffffff 10000400 ffffffff 20000000 ffffffff")
DENIAL = "missing or invalid dedicated relay credential"


@unittest.skipUnless(os.name == "posix", "POSIX service credential tests")
class Credentials(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.directory = self.base / "mount"
        self.directory.mkdir(mode=0o700)
        self.path = self.directory / "BIAN_AG_KEY"
        self.synthetic = secrets.token_urlsafe(32)
        self.path.write_text(self.synthetic + "\r\n")
        self.path.chmod(0o400)
        env = patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.directory))
        env.start()
        self.addCleanup(env.stop)

    def refused(self):
        with self.assertRaises(ValueError) as caught:
            providers.relay_secret()
        self.assertEqual(str(caught.exception), DENIAL)

    @contextmanager
    def linux(self, acl=ACCESS, *, owner=0, group=0, uid=SERVICE, mode=0o440):
        """Substitute only OS-specific observations, leaving open/read/close real."""
        descriptors = []
        real_stat = os.fstat
        real_read = os.read

        def observe(fd):
            info = real_stat(fd)
            if stat.S_ISDIR(info.st_mode):
                return SimpleNamespace(st_uid=0, st_mode=stat.S_IFDIR | 0o550)
            descriptors.append(("stat", fd))
            return SimpleNamespace(st_mode=stat.S_IFREG | mode, st_uid=owner, st_gid=group,
                                   st_nlink=info.st_nlink, st_size=info.st_size, st_dev=info.st_dev,
                                   st_ino=info.st_ino, st_ctime_ns=info.st_ctime_ns,
                                   st_mtime_ns=info.st_mtime_ns)

        def access(fd, name):
            self.assertEqual(name, "system.posix_acl_access")
            descriptors.append(("acl", fd))
            if isinstance(acl, Exception):
                raise acl
            return acl

        def read(fd, length):
            descriptors.append(("read", fd))
            return real_read(fd, length)

        with (patch.object(providers, "sys", SimpleNamespace(platform="linux")),
              patch.object(os, "geteuid", return_value=uid),
              patch.object(os, "fstat", observe),
              patch.object(os, "getxattr", access, create=True),
              patch.object(os, "read", read)):
            yield descriptors

    def test_same_open_file_for_acl_checks_bounded_read_and_close(self):
        with self.linux() as operations:
            self.assertTrue(providers.relay_secret() == self.synthetic)
        self.assertEqual([op for op, _ in operations], ["stat", "acl", "read", "stat", "acl"])
        self.assertEqual(len({fd for _, fd in operations}), 1)
        with self.assertRaises(OSError):
            os.fstat(operations[0][1])

    def test_acl_user_only_not_group_bits(self):
        changes = {
            "different uid": {"uid": SERVICE + 1}, "service running as root": {"uid": 0},
            "wrong owner": {"owner": SERVICE}, "wrong group": {"group": SERVICE},
            "group writable": {"mode": 0o460}, "owner writable": {"mode": 0o640},
            "other readable": {"mode": 0o444}, "owner executable": {"mode": 0o540},
            "setuid": {"mode": 0o4440}, "wrong private owner": {"mode": 0o400, "owner": 998},
            "masked extra grant": {"mode": 0o400, "owner": SERVICE},
        }
        for label, change in changes.items():
            with self.subTest(label=label), self.linux(**change) as calls:
                self.refused()
                self.assertNotIn("read", dict(calls))

    def test_missing_unreadable_corrupt_or_overbroad_acl_never_reads_secret(self):
        invalid = [b"", None, ACCESS[:-1], ACCESS + b"\0", ACCESS + ACCESS[12:20],
                   ACCESS[:20] + bytes.fromhex("02000000 d2070000") + ACCESS[20:],
                   ACCESS[:28] + bytes.fromhex("08000400 03000000") + ACCESS[28:],
                   OSError(errno.ENODATA,"absent"), OSError(errno.ENOTSUP,"unsupported"),
                   OSError(errno.EACCES,"denied"), OSError(errno.EIO,"error"), NotImplementedError()]
        # Header, all tags, permissions, UID and undefined IDs must match.
        invalid += [ACCESS[:i] + bytes([ACCESS[i] ^ 4]) + ACCESS[i+1:] for i in range(len(ACCESS))]
        invalid += [ACCESS[:i] + b"\x06" + ACCESS[i+1:] for i in (6, 14, 30)]
        for i, acl in enumerate(invalid):
            with self.subTest(case=i), self.linux(acl) as calls:
                self.refused()
                self.assertNotIn("read", dict(calls))

    def test_private_files_and_unsafe_modes(self):
        for mode in (0o400, 0o600):
            self.path.chmod(mode)
            self.assertTrue(providers.relay_secret() == self.synthetic)
            with self.linux(OSError(errno.ENODATA,"absent"), owner=SERVICE, mode=mode):
                self.assertTrue(providers.relay_secret() == self.synthetic)
        for mode in (0o440, 0o604, 0o640, 0o660, 0o700, 0o4600, 0o200):
            self.path.chmod(mode)
            self.refused()
        self.path.chmod(0o600)
        for contents in (b"a"*15, b"a"*4099, b"a"*4097, b"a"*32+b"\n\n", b"a"*20+b" b"):
            self.path.write_bytes(contents)
            self.refused()

    def test_links_traversal_redirected_directory_and_non_regular_files(self):
        actual = self.base / "actual"
        self.path.rename(actual)
        self.path.symlink_to(actual)
        self.refused()
        self.path.unlink()
        self.path.hardlink_to(actual)
        self.refused()
        self.path.unlink()
        os.mkfifo(self.path, 0o600)
        self.refused()
        self.path.unlink()
        actual.rename(self.path)
        link = self.base / "alias"
        link.symlink_to(self.directory, target_is_directory=True)
        parent = self.base / "ancestor"
        parent.symlink_to(self.base, target_is_directory=True)
        for location in (link, parent / "mount", self.directory / ".." / "mount", "", "relative"):
            with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(location)):
                self.refused()
        self.directory.chmod(0o770)
        self.refused()

    def test_metadata_or_acl_change_during_read_fails_closed(self):
        real_read = os.read

        def changed(fd, size):
            os.chmod(self.path, 0o640)
            return real_read(fd, size)

        with patch.object(os, "read", changed):
            self.refused()
        with self.linux(), patch.object(os,"getxattr",side_effect=[ACCESS, ACCESS[:-1]]):
            self.refused()

    def test_pinned_parent_and_file_not_reopened_by_name(self):
        real_read = os.read

        def swap(fd, size):
            self.directory.rename(self.base/"moved")
            self.directory.mkdir(mode=0o700)
            self.path.write_text(secrets.token_urlsafe(32))
            return real_read(fd, size)

        with patch.object(os, "read", swap):
            self.assertTrue(providers.relay_secret() == self.synthetic)

    def test_check_only_uses_exact_acl_without_network_or_credential_output(self):
        import tomllib
        config = (ROOT/"runtime"/"relay.example.toml").read_text().replace("/protected/test",str(self.base))
        config = config.replace("cloud_calls_per_day = 0","cloud_calls_per_day = 1")
        enabled = config.replace("enabled = false","enabled = true")
        with (patch("socket.socket",side_effect=AssertionError("unexpected network")),
              patch("socket.getaddrinfo",side_effect=AssertionError("unexpected DNS"))):
            with self.linux():
                self.assertTrue(bian_runtime.check(tomllib.loads(enabled)).providers.relay)
            with self.linux(b""):
                with self.assertRaisesRegex(ValueError,DENIAL):
                    bian_runtime.check(tomllib.loads(enabled))
            with patch.object(providers,"relay_secret",side_effect=AssertionError("default read")):
                self.assertIsNone(bian_runtime.check(tomllib.loads(config)).providers.relay)
        path = self.base / "test.toml"
        path.write_text(enabled)
        for mode, status in ((0o400,0),(0o440,2)):
            self.path.chmod(mode)
            result = subprocess.run([sys.executable,"-B",str(ROOT/"server"/"bian_runtime.py"),str(path),"--check"],
                                    capture_output=True, text=True, timeout=15, cwd=self.base,
                                    env=dict(PATH=os.environ["PATH"],HOME=str(self.base),
                                             CREDENTIALS_DIRECTORY=str(self.directory)))
            self.assertTrue(self.synthetic not in result.stdout+result.stderr)
            self.assertEqual(result.returncode,status)
            if status:
                self.assertIn(DENIAL,result.stderr)
