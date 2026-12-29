"""Install the pinned Gitleaks binary for local Git hooks and verification jobs."""

import hashlib
import io
import platform
import subprocess
import tarfile
import tempfile
from pathlib import Path

VERSION = "8.30.1"
# SHA-256 of the upstream release archives, not of their extracted contents.
DIGESTS = {
    "linux_x64": "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    "linux_arm64": "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080",
    "darwin_x64": "dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709",
    "darwin_arm64": "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5",
}


def install():
    dest = Path.home() / ".local/bin/gitleaks"
    if dest.exists() or dest.is_symlink():
        if subprocess.check_output([dest, "version"], text=True).strip() == VERSION:
            return dest
        raise SystemExit(f"Existing {dest} left unchanged. Install Gitleaks {VERSION} there.")
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)
    target = platform.system().lower() + "_" + arch
    if target not in DIGESTS:
        raise SystemExit(f"Install Gitleaks {VERSION} on PATH for {target}.")
    url = (f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}/"
           f"gitleaks_{VERSION}_{target}.tar.gz")
    data = subprocess.check_output(["curl", "-fsSL", "--max-time", "90", "--retry", "2", url])
    if hashlib.sha256(data).hexdigest() != DIGESTS[target]:
        raise SystemExit("Gitleaks archive checksum mismatch")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        binary = Path(folder) / "gitleaks"
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            binary.write_bytes(archive.extractfile("gitleaks").read())
        binary.chmod(0o755)
        dest.hardlink_to(binary)
    return dest


if __name__ == "__main__":
    print(f"Gitleaks {VERSION} ready at {install()}")
