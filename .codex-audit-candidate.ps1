param([Parameter(Mandatory=$true)][string]$CandidatePath)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ApNs = 'http://schemas.mindjet.com/MindManager/Application/2003'
$CorNs = 'http://schemas.mindjet.com/MindManager/Core/2003'
$MwNs = 'urn:morpheus-wire:governance:v1'

$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $CandidatePath).Path)
try {
    $entry = $zip.GetEntry('Document.xml')
    $reader = [IO.StreamReader]::new($entry.Open(), [Text.Encoding]::UTF8, $true)
    try { $xmlText = $reader.ReadToEnd() } finally { $reader.Dispose() }
} finally { $zip.Dispose() }

$doc = [Xml.XmlDocument]::new()
$doc.LoadXml($xmlText)
$ns = [Xml.XmlNamespaceManager]::new($doc.NameTable)
$ns.AddNamespace('ap', $ApNs)
$ns.AddNamespace('cor', $CorNs)

function Get-Topics { @($doc.SelectNodes('//ap:Topic', $ns)) }
function Get-Custom([Xml.XmlElement]$Topic) { $Topic.SelectSingleNode("./cor:Custom[@Uri='$MwNs']", $ns) }
function Get-Attr([Xml.XmlElement]$Custom, [string]$Name) { $Custom.GetAttribute($Name, $MwNs) }
function Get-Id([Xml.XmlElement]$Topic) { Get-Attr (Get-Custom $Topic) 'StableId' }
function Get-Text([Xml.XmlElement]$Topic) { $Topic.SelectSingleNode('./ap:Text', $ns).GetAttribute('PlainText') }
function Get-Children([Xml.XmlElement]$Topic) { @($Topic.SelectNodes('./ap:SubTopics/ap:Topic', $ns)) }

$topics = Get-Topics
$byId = @{}
$ids = @()
$oids = @()
$bookmarks = @()
$structureErrors = [Collections.Generic.List[string]]::new()
$governanceErrors = [Collections.Generic.List[string]]::new()
$labelErrors = [Collections.Generic.List[string]]::new()
$tagErrors = [Collections.Generic.List[string]]::new()
$usedOwners = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)

$allowed = @{
    Normativity = @('CANONICAL','EVIDENCE_PLAN','GUIDANCE','HARD_CONTRACT','HARD_RULE','INFORMATIVE_DECISION')
    Lifecycle = @('ACTIVE','BUILT','DEFERRED','NEW','REFACTOR')
    Evidence = @('CRITERIA_DEFINED','NOT_APPLICABLE','VERIFY')
    Gate = @('FEATURE_DISABLED','LAUNCH','M0','M1','M-1','M4','NONE','SPIKE')
    SpecState = @('ACTIVE','PROVISIONAL','RATIFIED')
    Criticality = @('C0','C1','C2','C3')
    DecisionStatus = @('ACCEPTED','NOT_APPLICABLE','PENDING')
}

foreach ($topic in $topics) {
    $customs = @($topic.SelectNodes("./cor:Custom[@Uri='$MwNs']", $ns))
    if ($customs.Count -ne 1) {
        [void]$structureErrors.Add("governance-custom-count:$($customs.Count):$(Get-Text $topic)")
        continue
    }
    $custom = $customs[0]
    $id = Get-Attr $custom 'StableId'
    $ids += $id
    $oids += $topic.GetAttribute('OId')
    $byId[$id] = $topic
    $bookmark = $topic.SelectSingleNode('./ap:Bookmark', $ns)
    $bookmarkName = if ($null -eq $bookmark) { '' } else { $bookmark.GetAttribute('Name') }
    $bookmarks += $bookmarkName

    if ($id -notmatch '^MW-[A-Z]+-[0-9]{4}$') { [void]$structureErrors.Add("stable-id-format:$id") }
    if ($custom.GetAttribute('Index') -ne '50') { [void]$structureErrors.Add("custom-index:$id") }
    if ($bookmarkName -ne $id) { [void]$structureErrors.Add(('bookmark:{0}:{1}' -f $id,$bookmarkName)) }
    $plainText = Get-Text $topic
    if (-not $plainText.StartsWith("$id · ", [StringComparison]::Ordinal)) { [void]$structureErrors.Add("text-prefix:$id") }

    foreach ($field in @('StableId','OwnerRole','Normativity','Lifecycle','Evidence','Gate','SpecState','Criticality','DecisionStatus')) {
        if (-not $custom.HasAttribute($field, $MwNs)) { [void]$governanceErrors.Add(('missing-{0}:{1}' -f $field,$id)) }
    }
    foreach ($field in @('Normativity','Lifecycle','Evidence','Gate','SpecState','Criticality','DecisionStatus')) {
        $value = Get-Attr $custom $field
        if ($allowed[$field] -notcontains $value) { [void]$governanceErrors.Add(('invalid-{0}:{1}:{2}' -f $field,$id,$value)) }
    }
    foreach ($field in @('OwnerRole','DecisionOwnerRole','ExecutionOwnerRole')) {
        if ($custom.HasAttribute($field, $MwNs)) { [void]$usedOwners.Add((Get-Attr $custom $field)) }
    }

    $decisionOwner = if ($custom.HasAttribute('DecisionOwnerRole', $MwNs)) { Get-Attr $custom 'DecisionOwnerRole' } else { 'none' }
    $executionOwner = if ($custom.HasAttribute('ExecutionOwnerRole', $MwNs)) { Get-Attr $custom 'ExecutionOwnerRole' } else { 'none' }
    $expectedLabels = @(
        "id:$id",
        "norm:$((Get-Attr $custom 'Normativity').ToLowerInvariant())",
        "spec:$((Get-Attr $custom 'SpecState').ToLowerInvariant())",
        "delivery:$((Get-Attr $custom 'Lifecycle').ToLowerInvariant())",
        "verify:$((Get-Attr $custom 'Evidence').ToLowerInvariant())",
        "criticality:$(Get-Attr $custom 'Criticality')",
        "gate:$((Get-Attr $custom 'Gate').ToLowerInvariant())",
        "decision:$((Get-Attr $custom 'DecisionStatus').ToLowerInvariant())",
        "owner:$(Get-Attr $custom 'OwnerRole')",
        "decision_owner:$decisionOwner",
        "execution_owner:$executionOwner"
    )
    $actualLabels = @($topic.SelectNodes('./ap:TextLabels/ap:TextLabel', $ns) | ForEach-Object { $_.GetAttribute('TextLabelName') })
    if ($actualLabels.Count -ne 11 -or ($actualLabels -join "`n") -cne ($expectedLabels -join "`n")) {
        [void]$labelErrors.Add($id)
    }

    foreach ($pair in @(@('NORMATIVE','Normativity'),@('LIFECYCLE','Lifecycle'),@('EVIDENCE','Evidence'),@('GATE','Gate'))) {
        $match = [regex]::Match($plainText, '\[' + $pair[0] + ':([^\]]+)\]')
        if ($match.Success -and $match.Groups[1].Value -cne (Get-Attr $custom $pair[1])) {
            [void]$tagErrors.Add(('{0}:{1}:{2}:{3}' -f $id,$pair[0],$match.Groups[1].Value,(Get-Attr $custom $pair[1])))
        }
    }
}

$registeredOwners = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
foreach ($registryId in @('MW-DOC-0032','MW-DOC-0033')) {
    $text = Get-Text $byId[$registryId]
    $payload = $text.Substring($text.IndexOf('values:', [StringComparison]::Ordinal) + 7).Trim()
    $suffixIndex = $payload.IndexOf('. No unregistered', [StringComparison]::Ordinal)
    if ($suffixIndex -ge 0) { $payload = $payload.Substring(0, $suffixIndex) }
    $payload = $payload.TrimEnd('.')
    foreach ($role in $payload.Split(';')) { [void]$registeredOwners.Add($role.Trim()) }
}
$badOwners = @($usedOwners | Where-Object { -not $registeredOwners.Contains($_) } | Sort-Object)

$accepted = [Collections.Generic.List[string]]::new()
$pending = [Collections.Generic.List[string]]::new()
$decisionErrors = [Collections.Generic.List[string]]::new()
$targetErrors = [Collections.Generic.List[string]]::new()
$normativeKinds = @('CANONICAL','HARD_CONTRACT','HARD_RULE')
foreach ($topic in $topics) {
    $custom = Get-Custom $topic
    $id = Get-Id $topic
    $text = Get-Text $topic
    $status = Get-Attr $custom 'DecisionStatus'
    if ($status -eq 'ACCEPTED') {
        [void]$accepted.Add($id)
        if ($id -notmatch '^MW-DEC-') { [void]$decisionErrors.Add("accepted-outside-dec:$id") }
        foreach ($field in @('accepted_at=','outcome=','owner=','context=','rationale=','consequences=','review_trigger=','CanonicalTargetIds=[')) {
            if ($text.IndexOf($field, [StringComparison]::Ordinal) -lt 0) { [void]$decisionErrors.Add(('accepted-missing:{0}:{1}' -f $id,$field)) }
        }
        if ((Get-Attr $custom 'Normativity') -ne 'INFORMATIVE_DECISION' -or
            (Get-Attr $custom 'SpecState') -ne 'RATIFIED' -or
            (Get-Attr $custom 'Gate') -ne 'NONE' -or
            -not $custom.HasAttribute('DecisionOwnerRole', $MwNs)) {
            [void]$decisionErrors.Add("accepted-governance:$id")
        }
    } elseif ($status -eq 'PENDING') {
        [void]$pending.Add($id)
        if ($id -notmatch '^MW-SPIKE-' -or
            (Get-Attr $custom 'SpecState') -ne 'PROVISIONAL' -or
            -not $custom.HasAttribute('DecisionOwnerRole', $MwNs) -or
            -not $custom.HasAttribute('ExecutionOwnerRole', $MwNs)) {
            [void]$decisionErrors.Add("pending-governance:$id")
        }
    } else {
        if ($custom.HasAttribute('DecisionOwnerRole', $MwNs) -or $custom.HasAttribute('ExecutionOwnerRole', $MwNs)) {
            [void]$decisionErrors.Add("owner-on-nondecision:$id")
        }
    }
    if ($status -ne 'NOT_APPLICABLE') {
        $targetMatch = [regex]::Match($text, 'CanonicalTargetIds=\[([^\]]+)\]')
        if (-not $targetMatch.Success) {
            [void]$targetErrors.Add("missing-target-list:$id")
        } else {
            foreach ($target in @($targetMatch.Groups[1].Value.Split(',') | ForEach-Object { $_.Trim() })) {
                if (-not $byId.ContainsKey($target)) {
                    [void]$targetErrors.Add(('missing-target:{0}:{1}' -f $id,$target))
                } else {
                    $targetCustom = Get-Custom $byId[$target]
                    if ($normativeKinds -notcontains (Get-Attr $targetCustom 'Normativity') -or (Get-Attr $targetCustom 'SpecState') -ne 'RATIFIED') {
                        [void]$targetErrors.Add(('nonnormative-target:{0}:{1}' -f $id,$target))
                    }
                }
            }
        }
    }
}

$guidanceResidual = [Collections.Generic.List[string]]::new()
$normativeNotRatified = [Collections.Generic.List[string]]::new()
$criticalityErrors = [Collections.Generic.List[string]]::new()
$criticalityRank = @{ C0=0; C1=1; C2=2; C3=3 }
foreach ($topic in $topics) {
    $custom = Get-Custom $topic
    $id = Get-Id $topic
    if ($normativeKinds -contains (Get-Attr $custom 'Normativity') -and (Get-Attr $custom 'SpecState') -ne 'RATIFIED') {
        [void]$normativeNotRatified.Add($id)
    }
    if ((Get-Attr $custom 'Gate') -eq 'LAUNCH' -and $criticalityRank[(Get-Attr $custom 'Criticality')] -gt 1) {
        [void]$criticalityErrors.Add(('launch:{0}:{1}' -f $id,(Get-Attr $custom 'Criticality')))
    }
    if ($id -match '^MW-DOD-' -and (Get-Attr $custom 'Criticality') -ne 'C1') { [void]$criticalityErrors.Add(('dod:{0}:{1}' -f $id,(Get-Attr $custom 'Criticality'))) }
    if ($id -match '^MW-SPATIAL-000[2-9]$|^MW-SPATIAL-0010$' -and (Get-Attr $custom 'Criticality') -ne 'C2') { [void]$criticalityErrors.Add(('m0-spatial:{0}:{1}' -f $id,(Get-Attr $custom 'Criticality'))) }

    if ($topic.ParentNode.LocalName -eq 'SubTopics' -and $topic.ParentNode.ParentNode.LocalName -eq 'Topic') {
        $parentCustom = Get-Custom $topic.ParentNode.ParentNode
        if ((Get-Attr $custom 'Normativity') -eq 'GUIDANCE' -and
            (Get-Attr $custom 'SpecState') -eq 'ACTIVE' -and
            $normativeKinds -contains (Get-Attr $parentCustom 'Normativity') -and
            (Get-Attr $parentCustom 'SpecState') -eq 'RATIFIED' -and
            $id -notlike 'MW-NAV-*') {
            [void]$guidanceResidual.Add($id)
        }
    }
}

$allReferences = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
foreach ($topic in $topics) {
    foreach ($match in [regex]::Matches((Get-Text $topic), 'MW-[A-Z]+-[0-9]{4}')) { [void]$allReferences.Add($match.Value) }
}
$missingReferences = @($allReferences | Where-Object { -not $byId.ContainsKey($_) } | Sort-Object)

$stalePatterns = [ordered]@{
    TransitionRender = '\bTransitionRender\b'
    SemanticPlan = '\bSemanticPlan\b'
    GenericPlanCommit = '(?<!Priced)\bPlanCommit\b'
    AssemblyPlan = '\bassembly_plan\b'
    DeliveryProfileRevision = '\bdelivery_profile_revision\b'
    TypedReportRef = '\bTypedReportRefV1\b'
    AuthorityWatermark = '\bauthority_watermark\b'
    SubjectInputHash = '\bsubject\.input_hash\b'
    BoundaryTransitionSet = '\bBOUNDARY_TRANSITION_SET\b'
    BareAssetRef = '\bAssetRef\b(?!V1)'
    BareRenderProvenance = '\bRenderProvenance\b(?!V1)'
    BarePipelineRunState = '\bPipelineRunState\b(?!V1)'
    BarePipelineRun = '\bPipelineRun\b(?!V1)'
    BareTrailerVoiceRef = '\bTrailerVoiceRef\b(?!V1)'
    BareFilmDialogueQAProfileRef = '\bFilmDialogueQAProfileRef\b(?!V1)'
    MediaCandidateSet = '\bMEDIA_CANDIDATE_SET\b'
    UnselectedFrameSet = '(?<!SELECTED_)\bFRAME_SET\b'
    OrderedEligibleAssemblyItems = '\bordered_eligible_items\b'
    AssemblyEligibleItemPin = '\bAssemblyEligibleItemHashPinV1\b'
    ValidatorProfileHashes = '\bvalidator_profile_hashes\b'
    SingularFinalValidatorRole = '\bFINAL_VALIDATOR\b(?!_SET)'
}
$staleHits = [ordered]@{}
foreach ($item in $stalePatterns.GetEnumerator()) {
    $hits = @($topics | Where-Object { [regex]::IsMatch((Get-Text $_), $item.Value) } | ForEach-Object { Get-Id $_ })
    if ($hits.Count -gt 0) { $staleHits[$item.Key] = $hits -join ',' }
}

function Get-JcsSha256($Value) {
    $payload = [object[]]@($Value)
    $json = ConvertTo-Json -InputObject $payload -Depth 20 -Compress
    $nodeCode = @'
const crypto = require("crypto");
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", chunk => input += chunk);
process.stdin.on("end", () => {
  const normalize = value => {
    if (typeof value === "string") return value.normalize("NFC");
    if (Array.isArray(value)) return value.map(normalize);
    if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map(key => [key, normalize(value[key])]));
    return value;
  };
  const jcs = JSON.stringify(normalize(JSON.parse(input)));
  process.stdout.write(crypto.createHash("sha256").update(Buffer.from(jcs, "utf8")).digest("hex"));
});
'@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($nodeCode))
    $bootstrap = "eval(Buffer.from('$encoded','base64').toString('utf8'))"
    $psi = [Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = (Get-Command node -ErrorAction Stop).Source
    $psi.Arguments = '-e "' + $bootstrap + '"'
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($psi)
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $process.StandardInput.BaseStream.Close()
    $digest = $process.StandardOutput.ReadToEnd().Trim()
    $errorText = $process.StandardError.ReadToEnd()
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw "Node JCS failed: $errorText" }
    $process.Dispose()
    $digest
}

$root = $doc.SelectSingleNode('/ap:Map/ap:OneTopic/ap:Topic', $ns)
$hashRows = [Collections.Generic.List[object]]::new()
function Add-HashRows([Xml.XmlElement]$Topic, [string]$ParentId) {
    $custom = Get-Custom $Topic
    $siblings = if ($Topic -eq $root) { @($root) } else { @($Topic.ParentNode.SelectNodes('./ap:Topic', $ns)) }
    $plainText = Get-Text $Topic
    if ((Get-Id $Topic) -eq 'MW-DOC-0021') {
        $plainText = [regex]::Replace($plainText, '(?<=Artifact logical map hash v2: )[0-9a-f]{64}(?= \()', 'SELF')
    }
    $decisionOwner = if ($custom.HasAttribute('DecisionOwnerRole', $MwNs)) { Get-Attr $custom 'DecisionOwnerRole' } else { $null }
    $executionOwner = if ($custom.HasAttribute('ExecutionOwnerRole', $MwNs)) { Get-Attr $custom 'ExecutionOwnerRole' } else { $null }
    $row = [pscustomobject]@{
        stable_id = Get-Id $Topic
        parent_stable_id = $ParentId
        sibling_order = [Array]::IndexOf($siblings, $Topic)
        plain_text = $plainText
        owner_role = Get-Attr $custom 'OwnerRole'
        decision_owner_role = $decisionOwner
        execution_owner_role = $executionOwner
        normativity = Get-Attr $custom 'Normativity'
        lifecycle = Get-Attr $custom 'Lifecycle'
        evidence = Get-Attr $custom 'Evidence'
        gate = Get-Attr $custom 'Gate'
        spec_state = Get-Attr $custom 'SpecState'
        criticality = Get-Attr $custom 'Criticality'
        decision_status = Get-Attr $custom 'DecisionStatus'
    }
    [void]$hashRows.Add($row)
    foreach ($child in Get-Children $Topic) { Add-HashRows $child $row.stable_id }
}
Add-HashRows $root ''
$computedLogicalHash = Get-JcsSha256 @($hashRows)
$logicalText = Get-Text $byId['MW-DOC-0021']
$declaredLogicalHash = [regex]::Match($logicalText, 'Artifact logical map hash v2: ([0-9a-f]{64})').Groups[1].Value

$goldenRow = [pscustomobject]@{
    stable_id = 'MW-MAP-0001'
    parent_stable_id = ''
    sibling_order = 0
    plain_text = 'MW-MAP-0001 · Example'
    owner_role = 'Product & Architecture Owner'
    decision_owner_role = $null
    execution_owner_role = $null
    normativity = 'CANONICAL'
    lifecycle = 'ACTIVE'
    evidence = 'NOT_APPLICABLE'
    gate = 'NONE'
    spec_state = 'RATIFIED'
    criticality = 'C1'
    decision_status = 'NOT_APPLICABLE'
}
$computedGoldenHash = Get-JcsSha256 @($goldenRow)
$declaredGoldenHash = [regex]::Match((Get-Text $byId['MW-DOC-0035']), 'SHA-256 is ([0-9a-f]{64})').Groups[1].Value

$longest = @($topics | ForEach-Object { [pscustomobject]@{ Id=(Get-Id $_); Length=(Get-Text $_).Length } } | Sort-Object Length -Descending | Select-Object -First 15)

[pscustomobject]@{
    TopicCount = $topics.Count
    UniqueStableIds = @($ids | Sort-Object -Unique).Count
    UniqueOIds = @($oids | Sort-Object -Unique).Count
    UniqueBookmarks = @($bookmarks | Sort-Object -Unique).Count
    StructureErrors = $structureErrors.Count
    GovernanceErrors = $governanceErrors.Count
    LabelErrors = $labelErrors.Count
    VisibleTagErrors = $tagErrors.Count
    RegisteredOwnerCount = $registeredOwners.Count
    UsedOwnerCount = $usedOwners.Count
    BadOwners = $badOwners -join ','
    AcceptedDecisionCount = $accepted.Count
    PendingDecisionCount = $pending.Count
    DecisionErrors = $decisionErrors -join ' | '
    TargetErrors = $targetErrors -join ' | '
    GuidanceResidual = $guidanceResidual -join ','
    NormativeNotRatified = $normativeNotRatified -join ','
    CriticalityErrors = $criticalityErrors -join ' | '
    CrossReferenceCount = $allReferences.Count
    MissingCrossReferences = $missingReferences -join ','
    StaleHits = ($staleHits.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' | '
    DeclaredLogicalHash = $declaredLogicalHash
    ComputedLogicalHash = $computedLogicalHash
    LogicalHashMatches = $computedLogicalHash -ceq $declaredLogicalHash
    DeclaredGoldenHash = $declaredGoldenHash
    ComputedGoldenHash = $computedGoldenHash
    GoldenHashMatches = $computedGoldenHash -ceq $declaredGoldenHash
    LongestTopics = ($longest | ForEach-Object { "$($_.Id):$($_.Length)" }) -join ','
} | Format-List

if ($structureErrors.Count) { 'STRUCTURE:'; $structureErrors }
if ($governanceErrors.Count) { 'GOVERNANCE:'; $governanceErrors }
if ($labelErrors.Count) { 'LABELS:'; $labelErrors }
if ($tagErrors.Count) { 'TAGS:'; $tagErrors }
