"""Recover a private archive supplement to a new tar.gz file."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
from cryptography.fernet import Fernet


def owner_key(wrapped):
    if os.environ.get("MORPHEUS_ARCHIVE_RECOVERY_KEY"):
        return os.environ["MORPHEUS_ARCHIVE_RECOVERY_KEY"].encode()
    code = """Add-Type -AssemblyName System.Security
$blob=[Convert]::FromBase64String([Console]::In.ReadToEnd())
$key=[Security.Cryptography.ProtectedData]::Unprotect($blob,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
[Console]::Write([Convert]::ToBase64String($key))"""
    encoded = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", code],
        input=wrapped.encode(),
    )
    return base64.urlsafe_b64encode(base64.b64decode(encoded))


def recover(package, output):
    manifest = json.loads((package / "manifest.json").read_bytes())
    cipher = Fernet(owner_key(manifest["owner_wrapped_key"]))
    digest = hashlib.sha256()
    with output.open("xb") as stream:
        for name in manifest["parts"]:
            plain = cipher.decrypt((package / name).read_bytes())
            stream.write(plain)
            digest.update(plain)
    if digest.hexdigest() != manifest["sha256"]:
        raise ValueError("Recovered file failed SHA-256 verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("new_output_tar_gz", type=Path)
    args = parser.parse_args()
    recover(args.package, args.new_output_tar_gz)
