# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Marcel Petrick <mail@marcelpetrick.it>
#
# probe_windows_search.ps1 - report whether Windows Search could index PDF text here (#10).
#
# Read-only: it starts nothing, changes nothing and always succeeds. Used by native.yml to
# record what the runner offers. A Windows Server runner says nothing about Windows 10/11;
# that check stays manual (docs/windows-search.md).
$ErrorActionPreference = 'Continue'
$classes = 'HKLM:\SOFTWARE\Classes'
$ifilter = '{89BCB740-6119-101A-BCB7-00DD010655AF}'  # IID_IFilter

function Get-Default($path) {
    if (Test-Path -LiteralPath $path) { (Get-Item -LiteralPath $path).GetValue('') }
}

$os = Get-CimInstance Win32_OperatingSystem
"Windows:            $($os.Caption) $($os.Version)"
$service = Get-CimInstance Win32_Service -Filter "Name='WSearch'"
if ($service) { "WSearch service:    $($service.State), start mode $($service.StartMode)" }
else { 'WSearch service:    not installed' }
$handler = Get-Default "$classes\.pdf\PersistentHandler"
"PDF handler:        $(if ($handler) { $handler } else { 'none registered' })"
if ($handler) {
    $filter = Get-Default "$classes\CLSID\$handler\PersistentAddinsRegistered\$ifilter"
    "PDF IFilter:        $(if ($filter) { $filter } else { 'none registered' })"
    if ($filter) { "PDF IFilter DLL:    $(Get-Default "$classes\CLSID\$filter\InprocServer32")" }
}
$long = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'
"LongPathsEnabled:   $($long.LongPathsEnabled)"
exit 0
