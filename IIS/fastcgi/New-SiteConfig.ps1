[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SiteDirectory,
    [Parameter(Mandatory)][uri]$PublicOrigin,
    [Parameter(Mandatory)][string]$SecretFile
)

$ErrorActionPreference = 'Stop'
$site = (Get-Item -LiteralPath $SiteDirectory).FullName
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$secret = (Get-Item -LiteralPath $SecretFile).FullName
$python = (Resolve-Path -LiteralPath (Join-Path $root 'venv_iis\Scripts\python.exe')).Path
$wfastcgi = (Resolve-Path -LiteralPath (Join-Path $root 'venv_iis\Lib\site-packages\wfastcgi.py')).Path
if (!$PublicOrigin.IsAbsoluteUri -or $PublicOrigin.Scheme -notin @('http', 'https') -or
    $PublicOrigin.AbsolutePath -ne '/' -or $PublicOrigin.Query -or $PublicOrigin.Fragment -or $PublicOrigin.UserInfo) {
    throw 'Supply the site origin as scheme and hostname with an optional port.'
}
if ((Get-ChildItem -LiteralPath $site -Force | Select-Object -First 1)) {
    throw 'Use a dedicated empty IIS site directory.'
}
$sitePrefix = $site.TrimEnd('\') + '\'
$rootPrefix = $root.TrimEnd('\') + '\'
if ($rootPrefix.StartsWith($sitePrefix, 'OrdinalIgnoreCase') -or
    $sitePrefix.StartsWith($rootPrefix, 'OrdinalIgnoreCase') -or
    $secret.StartsWith($sitePrefix, 'OrdinalIgnoreCase')) {
    throw 'The IIS physical root must be separate from the application and key.'
}

[xml]$config = @'
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <appSettings>
    <add key="WSGI_HANDLER" value="portal_gateway.application" />
    <add key="PYTHONPATH" value="" />
    <add key="IIS_PUBLIC_ORIGIN" value="" />
    <add key="IIS_PROXY_SECRET_FILE" value="" />
  </appSettings>
  <system.webServer>
    <handlers>
      <clear />
      <add name="MashanetFastCGI" path="*" verb="*" modules="FastCgiModule"
           scriptProcessor="" resourceType="Unspecified" requireAccess="Script" />
    </handlers>
    <security>
      <requestFiltering>
        <requestLimits maxAllowedContentLength="104857600" />
      </requestFiltering>
    </security>
    <directoryBrowse enabled="false" />
    <httpErrors existingResponse="PassThrough" />
  </system.webServer>
</configuration>
'@

$settings = @{
    PYTHONPATH = $PSScriptRoot
    IIS_PUBLIC_ORIGIN = $PublicOrigin.GetLeftPart([UriPartial]::Authority).ToLowerInvariant()
    IIS_PROXY_SECRET_FILE = $secret
}
foreach ($setting in $config.configuration.appSettings.add) {
    if ($settings.ContainsKey($setting.key)) { $setting.SetAttribute('value', $settings[$setting.key]) }
}
$config.configuration.'system.webServer'.handlers.add.SetAttribute('scriptProcessor', "$python|$wfastcgi")
$webConfig = Join-Path $site 'web.config'
$output = [IO.File]::Open($webConfig, [IO.FileMode]::CreateNew)
try {
    $config.Save($output)
} finally {
    $output.Dispose()
}
Write-Output "Generated config $webConfig"
Write-Output "FastCGI executable $python"
Write-Output "FastCGI arguments $wfastcgi"
