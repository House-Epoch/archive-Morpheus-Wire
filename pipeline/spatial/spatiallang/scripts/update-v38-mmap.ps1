param(
  [switch]$Check
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$repoRoot = Split-Path -Parent $PSScriptRoot
$manifestPath = Join-Path $repoRoot 'spec\v38-mmap-corrections.json'
$utf8 = New-Object System.Text.UTF8Encoding($false, $true)
$manifestText = $utf8.GetString([System.IO.File]::ReadAllBytes($manifestPath))
$manifest = $manifestText | ConvertFrom-Json
$mapPath = Join-Path $repoRoot $manifest.mapPath

function Get-Sha256([byte[]]$Bytes) {
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    return ([System.BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant()
  } finally {
    $sha.Dispose()
  }
}

function Get-EntryBytes($Archive, [string]$Name) {
  $entry = $Archive.GetEntry($Name)
  if ($null -eq $entry) { throw "Missing archive entry: $Name" }
  $stream = $entry.Open()
  try {
    $memory = New-Object System.IO.MemoryStream
    try {
      $stream.CopyTo($memory)
      return $memory.ToArray()
    } finally {
      $memory.Dispose()
    }
  } finally {
    $stream.Dispose()
  }
}

function Escape-XmlAttribute([string]$Value) {
  return $Value.Replace('&', '&amp;').Replace('<', '&lt;').Replace('>', '&gt;').Replace('"', '&quot;').Replace("`r", '&#xD;').Replace("`n", '&#xA;')
}

function Get-TopicIndex([string]$DocumentText) {
  $document = New-Object System.Xml.XmlDocument
  $document.PreserveWhitespace = $true
  $document.LoadXml($DocumentText)
  $namespaces = New-Object System.Xml.XmlNamespaceManager($document.NameTable)
  $namespaces.AddNamespace('ap', 'http://schemas.mindjet.com/MindManager/Application/2003')
  $index = @{}
  $topics = $document.SelectNodes('//ap:Topic', $namespaces)
  foreach ($topic in $topics) {
    $oid = [string]$topic.GetAttribute('OId')
    if ($index.ContainsKey($oid)) { throw "Duplicate topic OId: $oid" }
    $textNode = $topic.SelectSingleNode('./ap:Text', $namespaces)
    if ($null -eq $textNode) { throw "Topic has no direct Text node: $oid" }
    $index[$oid] = [string]$textNode.GetAttribute('PlainText')
  }
  return [pscustomobject]@{
    Document = $document
    Namespaces = $namespaces
    Topics = $topics
    Index = $index
  }
}

function Get-CentralMadeBy([byte[]]$Bytes) {
  $result = @{}
  for ($offset = 0; $offset -le $Bytes.Length - 46; $offset++) {
    if ([System.BitConverter]::ToUInt32($Bytes, $offset) -ne 0x02014b50) { continue }
    $nameLength = [System.BitConverter]::ToUInt16($Bytes, $offset + 28)
    $extraLength = [System.BitConverter]::ToUInt16($Bytes, $offset + 30)
    $commentLength = [System.BitConverter]::ToUInt16($Bytes, $offset + 32)
    $name = [System.Text.Encoding]::UTF8.GetString($Bytes, $offset + 46, $nameLength)
    $result[$name] = [System.BitConverter]::ToUInt16($Bytes, $offset + 4)
    $offset += 45 + $nameLength + $extraLength + $commentLength
  }
  return $result
}

function Restore-CentralMadeBy([string]$Path, $Expected) {
  $bytes = [System.IO.File]::ReadAllBytes($Path)
  $seen = @{}
  for ($offset = 0; $offset -le $bytes.Length - 46; $offset++) {
    if ([System.BitConverter]::ToUInt32($bytes, $offset) -ne 0x02014b50) { continue }
    $nameLength = [System.BitConverter]::ToUInt16($bytes, $offset + 28)
    $extraLength = [System.BitConverter]::ToUInt16($bytes, $offset + 30)
    $commentLength = [System.BitConverter]::ToUInt16($bytes, $offset + 32)
    $name = [System.Text.Encoding]::UTF8.GetString($bytes, $offset + 46, $nameLength)
    if (-not $Expected.ContainsKey($name)) { throw "Unexpected central directory entry: $name" }
    $madeBy = [uint16]$Expected[$name]
    $bytes[$offset + 4] = [byte]($madeBy -band 0xff)
    $bytes[$offset + 5] = [byte](($madeBy -shr 8) -band 0xff)
    $seen[$name] = $true
    $offset += 45 + $nameLength + $extraLength + $commentLength
  }
  foreach ($name in $Expected.Keys) {
    if (-not $seen.ContainsKey($name)) { throw "Central directory entry disappeared: $name" }
  }
  [System.IO.File]::WriteAllBytes($Path, $bytes)
}

if (-not (Test-Path -LiteralPath $mapPath)) { throw "Map not found: $mapPath" }
$sourceBytes = [System.IO.File]::ReadAllBytes($mapPath)
$sourceSha = Get-Sha256 $sourceBytes
$centralMadeBy = Get-CentralMadeBy $sourceBytes

$sourceArchive = [System.IO.Compression.ZipFile]::OpenRead($mapPath)
try {
  $entryNames = @($sourceArchive.Entries | ForEach-Object { $_.FullName })
  $entryMetadata = @{}
  $xsdHashes = @{}
  foreach ($entry in $sourceArchive.Entries) {
    $entryMetadata[$entry.FullName] = [pscustomobject]@{
      LastWriteTime = $entry.LastWriteTime
      ExternalAttributes = $entry.ExternalAttributes
    }
    if ($entry.FullName.StartsWith('xsd/')) {
      $xsdHashes[$entry.FullName] = Get-Sha256 (Get-EntryBytes $sourceArchive $entry.FullName)
    }
  }
  $documentBytes = Get-EntryBytes $sourceArchive 'Document.xml'
} finally {
  $sourceArchive.Dispose()
}

$documentText = $utf8.GetString($documentBytes)
$before = Get-TopicIndex $documentText
$desired = @{}
foreach ($oid in $before.Index.Keys) {
  $value = [string]$before.Index[$oid]
  if ($oid -ne [string]$manifest.legacyAliasTableOId) {
    foreach ($aliasProperty in $manifest.legacyAliases.PSObject.Properties) {
      $pattern = '(?<![a-z])' + [System.Text.RegularExpressions.Regex]::Escape($aliasProperty.Name) + '(?![a-z])'
      $value = [System.Text.RegularExpressions.Regex]::Replace($value, $pattern, [string]$aliasProperty.Value)
    }
  }
  $desired[$oid] = $value
}

foreach ($correction in $manifest.corrections.PSObject.Properties) {
  if (-not $before.Index.ContainsKey($correction.Name)) { throw "Correction OId not found: $($correction.Name)" }
  $desired[$correction.Name] = [string]$correction.Value
}

$pending = New-Object System.Collections.Generic.List[string]
foreach ($oid in $desired.Keys) {
  if ([string]$before.Index[$oid] -ne [string]$desired[$oid]) { $pending.Add($oid) }
}

if ($pending.Count -eq 0) {
  Write-Output "v3.8 mmap corrections already applied; topics=$($before.Topics.Count); sha256=$sourceSha"
  exit 0
}

if ($Check) { throw "$($pending.Count) mmap text corrections are pending" }
if ($sourceSha -ne [string]$manifest.sourceSha256) {
  throw "Refusing to update unexpected mmap bytes. Expected $($manifest.sourceSha256), found $sourceSha"
}

foreach ($oid in $pending) {
  $oldText = [string]$before.Index[$oid]
  $newText = [string]$desired[$oid]
  $needle = 'PlainText="' + (Escape-XmlAttribute $oldText) + '"'
  $replacement = 'PlainText="' + (Escape-XmlAttribute $newText) + '"'
  $first = $documentText.IndexOf($needle, [System.StringComparison]::Ordinal)
  if ($first -lt 0) { throw "Raw PlainText attribute not found for OId $oid" }
  $second = $documentText.IndexOf($needle, $first + $needle.Length, [System.StringComparison]::Ordinal)
  if ($second -ge 0) { throw "Raw PlainText attribute is not unique for OId $oid" }
  $documentText = $documentText.Substring(0, $first) + $replacement + $documentText.Substring($first + $needle.Length)
}

if ($documentText.Contains("`r")) { throw 'Document.xml unexpectedly contains CR characters' }
$after = Get-TopicIndex $documentText
if ($after.Topics.Count -ne 561) { throw "Expected 561 topics, found $($after.Topics.Count)" }
if ($after.Index.Count -ne $before.Index.Count) { throw 'OId count changed' }
foreach ($oid in $before.Index.Keys) {
  if (-not $after.Index.ContainsKey($oid)) { throw "OId disappeared: $oid" }
}
if ([string]$after.Index[[string]$manifest.rootOId] -ne [string]$manifest.rootText) { throw 'Root topic does not match v3.8 authority' }

$textSet = @{}
foreach ($oid in $after.Index.Keys) {
  $value = [string]$after.Index[$oid]
  if ([string]::IsNullOrWhiteSpace($value)) { throw "Blank topic text: $oid" }
  if ($textSet.ContainsKey($value)) { throw "Duplicate topic text at $oid and $($textSet[$value])" }
  $textSet[$value] = $oid
}

$rootTopic = $after.Document.SelectSingleNode("//ap:Topic[@OId='$($manifest.rootOId)']", $after.Namespaces)
$topLevel = $rootTopic.SelectNodes('./ap:SubTopics/ap:Topic', $after.Namespaces)
if ($topLevel.Count -ne 17) { throw "Expected 17 top-level sections, found $($topLevel.Count)" }

$tempPath = $mapPath + '.codex.tmp'
if (Test-Path -LiteralPath $tempPath) { Remove-Item -LiteralPath $tempPath -Force }
[System.IO.File]::Copy($mapPath, $tempPath, $false)
try {
  $tempArchive = [System.IO.Compression.ZipFile]::Open($tempPath, [System.IO.Compression.ZipArchiveMode]::Update)
  try {
    $entry = $tempArchive.GetEntry('Document.xml')
    if ($null -eq $entry) { throw 'Temporary archive lost Document.xml' }
    $stream = $entry.Open()
    try {
      $newBytes = $utf8.GetBytes($documentText)
      $stream.SetLength(0)
      $stream.Position = 0
      $stream.Write($newBytes, 0, $newBytes.Length)
    } finally {
      $stream.Dispose()
    }
    foreach ($archiveEntry in $tempArchive.Entries) {
      $archiveEntry.LastWriteTime = $entryMetadata[$archiveEntry.FullName].LastWriteTime
      $archiveEntry.ExternalAttributes = $entryMetadata[$archiveEntry.FullName].ExternalAttributes
    }
  } finally {
    $tempArchive.Dispose()
  }

  Restore-CentralMadeBy $tempPath $centralMadeBy

  $validatedArchive = [System.IO.Compression.ZipFile]::OpenRead($tempPath)
  try {
    $validatedNames = @($validatedArchive.Entries | ForEach-Object { $_.FullName })
    if ([string]::Join("`n", $validatedNames) -ne [string]::Join("`n", $entryNames)) { throw 'Archive entry order changed' }
    foreach ($entryName in $validatedNames) {
      $null = Get-EntryBytes $validatedArchive $entryName
    }
    foreach ($xsdName in $xsdHashes.Keys) {
      $actualHash = Get-Sha256 (Get-EntryBytes $validatedArchive $xsdName)
      if ($actualHash -ne $xsdHashes[$xsdName]) { throw "XSD payload changed: $xsdName" }
    }
    $validatedDocument = $utf8.GetString((Get-EntryBytes $validatedArchive 'Document.xml'))
  } finally {
    $validatedArchive.Dispose()
  }

  $validated = Get-TopicIndex $validatedDocument
  if ($validated.Topics.Count -ne 561 -or $validated.Index.Count -ne 561) { throw 'Temporary archive topic inventory is invalid' }
  foreach ($correction in $manifest.corrections.PSObject.Properties) {
    if ([string]$validated.Index[$correction.Name] -ne [string]$correction.Value) { throw "Correction did not persist: $($correction.Name)" }
  }

  Move-Item -LiteralPath $tempPath -Destination $mapPath -Force
} finally {
  if (Test-Path -LiteralPath $tempPath) { Remove-Item -LiteralPath $tempPath -Force }
}

$finalSha = Get-Sha256 ([System.IO.File]::ReadAllBytes($mapPath))
Write-Output "Applied $($pending.Count) text corrections; topics=561; sha256=$finalSha"
