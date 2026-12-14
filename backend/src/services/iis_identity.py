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

DIRECTORY_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.DirectoryServices
function Get-MashaanetProfile {
 param([Security.Principal.SecurityIdentifier]$ExpectedSid,[string]$ExpectedName,[hashtable]$Status)
 $flags = [DirectoryServices.AuthenticationTypes]::Secure -bor [DirectoryServices.AuthenticationTypes]::Signing -bor [DirectoryServices.AuthenticationTypes]::Sealing
 $basic=[string[]]@('displayName','mail','department','title','telephoneNumber')
 $attrs=[string[]]@('sAMAccountName','objectClass','objectSid','memberOf')
 $entry=$null
 $rootDse=$null
 $searchRoot=$null
 $search=$null
 $Status.Route='direct SID'
 try {
  try {
   # Same parameterless construction and Windows credentials as the earlier working test.
   $Status.Step='signed SID profile'
   $entry=New-Object DirectoryServices.DirectoryEntry
   $entry.psbase.Path='LDAP://<SID='+$ExpectedSid.Value+'>'
   $entry.psbase.AuthenticationType=$flags
   $entry.psbase.RefreshCache($basic)
   $Status.Step='signed SID identity and membership'
   $entry.psbase.RefreshCache([string[]]($attrs+$basic))
   $props=$entry.psbase.Properties
  } catch {
   $cause=$_.Exception.GetBaseException()
   $Status.First=('{0} | {1} | HRESULT {2:X8}' -f $Status.Step,$cause.GetType().Name,$cause.HResult)
   if ($cause -isnot [Runtime.InteropServices.COMException]) {throw}
   # A provider error can prevent a direct SID bind. Restrict the alternate
   # query to this exact binary SID in the current domain. No text from the
   # request is interpolated into the LDAP filter. No referrals are followed.
   $Status.Route='exact SID filter'
   $Status.Step='signed RootDSE'
   $rootDse=New-Object DirectoryServices.DirectoryEntry
   $rootDse.psbase.Path='LDAP://RootDSE'
   $rootDse.psbase.AuthenticationType=$flags
   $rootDse.psbase.RefreshCache([string[]]@('defaultNamingContext'))
   $nc=[string]$rootDse.psbase.Properties['defaultNamingContext'].Value
   if ($nc -notmatch '^DC=[^/\\]+$') {throw 'No domain naming context.'}
   $Status.Step='signed exact SID lookup'
   $searchRoot=New-Object DirectoryServices.DirectoryEntry
   $searchRoot.psbase.Path='LDAP://'+$nc
   $searchRoot.psbase.AuthenticationType=$flags
   $bytes=[byte[]]::new($ExpectedSid.BinaryLength)
   $ExpectedSid.GetBinaryForm($bytes,0)
   $encodedSid=($bytes | ForEach-Object { '\{0:X2}' -f $_ }) -join ''
   $search=[DirectoryServices.DirectorySearcher]::new($searchRoot)
   $search.Filter='(&(objectCategory=person)(objectClass=user)(objectSid='+$encodedSid+'))'
   $search.ReferralChasing=[DirectoryServices.ReferralChasingOption]::None
   $search.SizeLimit=1
   $search.ClientTimeout=[TimeSpan]::FromSeconds(6)
   $search.ServerTimeLimit=[TimeSpan]::FromSeconds(5)
   $search.PropertiesToLoad.AddRange([string[]]($attrs+$basic))
   $result=$search.FindOne()
   $Status.Step='exact SID result'
   if ($null -eq $result) {throw 'No matching account in this domain.'}
   $props=$result.Properties
  }
  $Status.Step='account verification'
  if ($props['objectSid'].Count -ne 1 -or $props['sAMAccountName'].Count -ne 1) {throw 'Identity attributes missing.'}
  $actualSid=[Security.Principal.SecurityIdentifier]::new([byte[]]$props['objectSid'][0],0)
  if ($actualSid.Value -ne $ExpectedSid.Value -or
      ![string]::Equals([string]$props['sAMAccountName'][0],$ExpectedName,[StringComparison]::OrdinalIgnoreCase) -or
      $props['objectClass'] -notcontains 'user' -or $props['objectClass'] -contains 'computer') {
   throw 'Account mismatch.'
  }
  $Status.Step='profile fields'
  $outputMap=[ordered]@{}
  $fields=[ordered]@{full_name='displayName';email='mail';department='department';job_title='title';phone='telephoneNumber'}
  foreach ($field in $fields.Keys) {
   $values=$props[$fields[$field]]
   $outputMap[$field]=''
   if ($values.Count -gt 0) {$outputMap[$field]=[string]$values[0]}
  }
  $outputMap['groups']=@($props['memberOf'] | ForEach-Object {if ($_){[string]$_}})
  return $outputMap
 } finally {
  if ($null -ne $search) {$search.Dispose()}
  if ($null -ne $searchRoot) {$searchRoot.psbase.Dispose()}
  if ($null -ne $rootDse) {$rootDse.psbase.Dispose()}
  if ($null -ne $entry) {$entry.psbase.Dispose()}
 }
}
$account = [Security.Principal.NTAccount]::new($env:PORTAL_DIRECTORY_ACCOUNT)
$sid = $account.Translate([Security.Principal.SecurityIdentifier])
if ($sid.Value -notmatch '^S-1-5-21-' -or !$sid.IsAccountSid()) { throw 'Expected domain identity.' }
$username = ($env:PORTAL_DIRECTORY_ACCOUNT -split '\\',2)[1]
$state = @{}
$details = Get-MashaanetProfile $sid $username $state
$details | ConvertTo-Json -Depth 4 -Compress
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
