param(
    [Parameter(Mandatory)][string]$Session
)

$ErrorActionPreference = 'Stop'
$sessionDir = (Resolve-Path -LiteralPath $Session).Path
$promptDir = Join-Path $sessionDir 'prompts'
New-Item -ItemType Directory -Path $promptDir -Force | Out-Null
$manifest = Get-Content -LiteralPath (Join-Path $sessionDir 'fixtures.json') -Raw | ConvertFrom-Json
$voice = New-Object -ComObject SAPI.SpVoice
$voice.Rate = 0
$voice.Volume = 100

foreach ($fixture in $manifest.fixtures.PSObject.Properties) {
    $index = 0
    foreach ($prompt in $fixture.Value.prompts) {
        $index++
        $path = Join-Path $promptDir "$($fixture.Name)-$index.wav"
        if (Test-Path -LiteralPath $path) {
            continue
        }
        $stream = New-Object -ComObject SAPI.SpFileStream
        $stream.Format.Type = 18 # SAFT16kHz16BitMono
        $stream.Open($path, 3, $false) # SSFMCreateForWrite
        try {
            $voice.AudioOutputStream = $stream
            $null = $voice.Speak($prompt, 0)
        } finally {
            $stream.Close()
        }
    }
}
$voice.Voice.GetDescription()
Get-ChildItem -LiteralPath $promptDir -Filter '*.wav' | Get-FileHash -Algorithm SHA256
