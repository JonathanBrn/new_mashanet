"""Verify IIS gateway identity and look up the authenticated Windows account."""

import base64
import hmac
import json
import os
import re
import subprocess
from pathlib import Path

from fastapi import HTTPException

from src.config import DEV_USERNAME

SECRET_FORMAT = re.compile(r"[0-9a-f]{64}", re.ASCII)
ACCOUNT_FORMAT = re.compile(r"([^\\/@\x00-\x20\x7f]+)\\([^\\/@\x00-\x1f\x7f]+)")
DOMAIN = os.getenv("IIS_AUTH_DOMAIN", "").strip()
SECRET = os.getenv("IIS_PROXY_SECRET", "")

DIRECTORY_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.DirectoryServices
$account = [Security.Principal.NTAccount]::new($env:PORTAL_DIRECTORY_ACCOUNT)
$sid = $account.Translate([Security.Principal.SecurityIdentifier]).Value
$flags = [System.DirectoryServices.AuthenticationTypes]'Secure, Signing, Sealing'
$entry = [System.DirectoryServices.DirectoryEntry]::new(('LDAP://<SID=' + $sid + '>'), $null, $null, $flags)
try {
    $entry.RefreshCache(@('displayName', 'mail', 'department', 'title', 'telephoneNumber', 'memberOf'))
    [ordered]@{
        full_name = [string]$entry.Properties['displayName'].Value
        email = [string]$entry.Properties['mail'].Value
        department = [string]$entry.Properties['department'].Value
        job_title = [string]$entry.Properties['title'].Value
        phone = [string]$entry.Properties['telephoneNumber'].Value
        groups = @($entry.Properties['memberOf'] | ForEach-Object { [string]$_ })
    } | ConvertTo-Json -Compress
} finally {
    $entry.Dispose()
}
"""


def check_configuration():
    if not DOMAIN or not ACCOUNT_FORMAT.fullmatch(DOMAIN + "\\check"):
        raise RuntimeError("Set IIS_AUTH_DOMAIN to one approved Windows domain.")
    if not SECRET_FORMAT.fullmatch(SECRET) or DEV_USERNAME:
        raise RuntimeError("IIS mode requires a valid gateway key and an empty DEV_USERNAME.")


def verified_account(request):
    if request.client is None or request.client.host != "127.0.0.1":
        raise HTTPException(403, "Untrusted connection")
    supplied = request.headers.getlist("x-portal-gateway-key")
    if (not SECRET_FORMAT.fullmatch(SECRET) or len(supplied) != 1
            or not hmac.compare_digest(SECRET.encode("ascii"), supplied[0].encode("utf-8"))):
        raise HTTPException(403, "Untrusted gateway")

    encoded = request.headers.getlist("x-portal-windows-account")
    if len(encoded) != 1 or len(encoded[0]) > 2048:
        raise HTTPException(401, "Windows user not identified by IIS")
    try:
        identity = base64.b64decode(encoded[0], validate=True).decode("utf-8")
    except ValueError:
        raise HTTPException(401, "Windows user not identified by IIS") from None
    account = ACCOUNT_FORMAT.fullmatch(identity)
    if not account or not DOMAIN or account[1].casefold() != DOMAIN.casefold():
        raise HTTPException(403, "Windows domain not allowed")
    return identity, account[2]


def profile(request):
    account, username = request.state.iis_account
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    directory_env = dict(os.environ, PORTAL_DIRECTORY_ACCOUNT=account)
    directory_env.pop("IIS_PROXY_SECRET", None)
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", DIRECTORY_SCRIPT],
            env=directory_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            timeout=15,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        details = json.loads(result.stdout)
        if not isinstance(details, dict) or not isinstance(details.get("groups"), list):
            raise ValueError("Unexpected directory response")
    except (OSError, ValueError, subprocess.SubprocessError):
        raise HTTPException(503, "Active Directory is unavailable") from None

    return {
        "username": username,
        **{field: details.get(field) or "N/A"
           for field in ("full_name", "email", "department", "job_title", "phone")},
        "groups": details["groups"],
    }
