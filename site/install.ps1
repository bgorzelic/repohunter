# RepoHunter installer for Windows PowerShell 5.1 and PowerShell 7.
#
#   irm https://repohunter.dev/install.ps1 | iex
#   irm https://raw.githubusercontent.com/bgorzelic/repohunter/main/site/install.ps1 | iex
#
# What it does, in order:
#   1. Looks at what you already have: uv, pipx or pip, and which AI agents are installed.
#   2. Installs RepoHunter with the installer you pick. With nothing to pick from, it installs
#      uv (https://docs.astral.sh/uv/) with uv's own installer and uses that.
#   3. Connects RepoHunter to an agent only if you say yes, or name it in -Connect.
#   4. Runs `repohunter doctor` and prints the first things to try.
#   5. Offers to run it once: on the checkout you are standing in, which is read on this machine
#      and uploads nothing, or on a public repo you name.
#
# It needs no administrator rights. It asks before each choice; with -Yes, or with no console
# to ask in, it takes the first installer found and connects nothing.
#
# Options. Piped into iex there is nowhere to put them, so set the environment variable first:
#   -Method uv|pipx|pip    $env:REPOHUNTER_METHOD     which installer to use
#   -Version X.Y.Z         $env:REPOHUNTER_VERSION    one release instead of the latest
#   -Connect LIST          $env:REPOHUNTER_CONNECT    agents to connect: claude,codex,gemini or all
#   -Try REPO              $env:REPOHUNTER_TRY        run once after installing: owner/repo, or .
#   -Yes                   $env:REPOHUNTER_YES=1      ask nothing
#   -DryRun                $env:REPOHUNTER_DRY_RUN=1  print the commands, run none
param(
    [string]$Method = $env:REPOHUNTER_METHOD,
    [string]$Version = $env:REPOHUNTER_VERSION,
    [string]$Connect = $env:REPOHUNTER_CONNECT,
    [string]$Try = $env:REPOHUNTER_TRY,
    [switch]$Yes,
    [switch]$DryRun
)

# Everything runs from this function so a download that stops halfway runs nothing.
function Install-RepoHunter {
    param([string]$Method, [string]$Version, [string]$Connect, [string]$Try, [bool]$Yes, [bool]$DryRun)

    function Say([string]$Text) { Write-Host $Text }
    function Fail([string]$Text) { throw "repohunter install: $Text" }
    function Have([string]$Name) { return [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

    # Prints the command, then runs it unless this is a dry run. True when it succeeded.
    function Run([string]$Exe, [string[]]$Arguments) {
        Say ("  > " + $Exe + " " + ($Arguments -join " "))
        if ($DryRun) { return $true }
        & $Exe @Arguments | Out-Host
        return ($LASTEXITCODE -eq 0)
    }

    function CanAsk {
        if ($Yes -or $DryRun) { return $false }
        if (-not [Environment]::UserInteractive) { return $false }
        try { return (-not [Console]::IsInputRedirected) } catch { return $false }
    }

    function PythonCommand {
        foreach ($name in @("py", "python3", "python")) {
            if (Have $name) { return $name }
        }
        return ""
    }

    function HavePip {
        $py = PythonCommand
        if (-not $py) { return $false }
        & $py -m pip --version *> $null
        return ($LASTEXITCODE -eq 0)
    }

    if ($Method -and (@("uv", "pipx", "pip") -notcontains $Method)) {
        Fail "-Method must be uv, pipx or pip, not '$Method'"
    }
    if ($Version -and ($Version -notmatch '^[0-9]+\.[0-9]+(\.[0-9A-Za-z]+)*$')) {
        Fail "-Version must look like 0.13.1, not '$Version'"
    }

    # 1. Which installer.
    $found = @()
    if (Have "uv") { $found += "uv" }
    if (Have "pipx") { $found += "pipx" }
    if (HavePip) { $found += "pip" }

    if ($Method) {
        # uv is the one this script can install for you.
        if (($found -notcontains $Method) -and ($Method -ne "uv")) {
            Fail "-Method $Method was asked for, but $Method is not installed."
        }
    } elseif ($found.Count -eq 0) {
        $Method = "uv"
    } else {
        $Method = $found[0]
        if (($found.Count -gt 1) -and (CanAsk)) {
            Say ("Installers found: " + ($found -join " "))
            $picked = (Read-Host "Install with which one? [$Method]").Trim()
            if ($picked) {
                if ($found -notcontains $picked) { Fail ("'$picked' is not one of: " + ($found -join " ")) }
                $Method = $picked
            }
        }
    }

    # 2. Install.
    $package = "repohunter"
    if ($Version) { $package = "repohunter==$Version" }
    Say "Installing $package with $Method ..."
    $bin = ""
    $pathHint = ""
    if ($Method -eq "uv") {
        if (-not (Have "uv")) {
            Say "No installer found. Installing uv from astral.sh ..."
            if ($DryRun) {
                Say "  > irm https://astral.sh/uv/install.ps1 | iex"
            } else {
                Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
                # uv's installer puts the binary here; this session has not re-read its PATH yet.
                $env:Path = (Join-Path $HOME ".local\bin") + ";" + $env:Path
                if (-not (Have "uv")) { Fail "uv was installed but is not on PATH. Open a new terminal and run this again." }
            }
        }
        if (-not (Run "uv" @("tool", "install", "--upgrade", $package))) { Fail "uv could not install $package." }
        if (-not $DryRun) { $bin = (& uv tool dir --bin 2>$null | Select-Object -First 1) }
        $pathHint = "uv tool update-shell"
    } elseif ($Method -eq "pipx") {
        if (-not (Run "pipx" @("install", "--force", $package))) { Fail "pipx could not install $package." }
        if (-not $DryRun) { $bin = (& pipx environment --value PIPX_BIN_DIR 2>$null | Select-Object -First 1) }
        $pathHint = "pipx ensurepath"
    } else {
        $py = PythonCommand
        if (-not (Run $py @("-m", "pip", "install", "--user", "--upgrade", $package))) {
            Fail "pip refused. Use uv instead: set `$env:REPOHUNTER_METHOD = 'uv' and run this again."
        }
        if (-not $DryRun) {
            $bin = (& $py -c "import os, sysconfig; print(sysconfig.get_path('scripts', os.name + '_user'))" 2>$null | Select-Object -First 1)
        }
        $pathHint = "add $bin to your PATH"
    }

    $rh = "repohunter"
    $mcp = "repohunter-mcp"
    if ($bin) {
        foreach ($ext in @(".exe", "")) {
            $candidate = Join-Path $bin ("repohunter" + $ext)
            if (Test-Path $candidate) {
                $rh = $candidate
                # A full path keeps the agent working even when its own PATH lacks the install directory.
                if (-not (Have "repohunter-mcp")) { $mcp = Join-Path $bin ("repohunter-mcp" + $ext) }
                break
            }
        }
    }

    # 3. Agents. Cursor and VS Code are connected from the install page, not a command.
    $names = @{ claude = "Claude Code"; codex = "Codex"; gemini = "Gemini CLI"; cursor = "Cursor"; vscode = "VS Code" }
    $commands = @{
        claude = @("claude", "mcp", "add", "repohunter", "--", $mcp)
        codex  = @("codex", "mcp", "add", "repohunter", "--", $mcp)
        gemini = @("gemini", "extensions", "install", "https://github.com/bgorzelic/repohunter")
    }
    $agents = @()
    if (Have "claude") { $agents += "claude" }
    if (Have "codex") { $agents += "codex" }
    if (Have "gemini") { $agents += "gemini" }
    if ((Have "cursor") -or (Test-Path (Join-Path $HOME ".cursor"))) { $agents += "cursor" }
    if (Have "code") { $agents += "vscode" }

    $wantedList = @()
    if ($Connect) { $wantedList = $Connect.Split(",") | ForEach-Object { $_.Trim() } }
    $done = @()
    $left = @()
    foreach ($agent in $agents) {
        if (-not $commands.ContainsKey($agent)) { $left += $agent; continue }
        $wanted = ($wantedList -contains "all") -or ($wantedList -contains $agent)
        if ((-not $wanted) -and (-not $Connect) -and (CanAsk)) {
            $reply = (Read-Host ("Connect RepoHunter to " + $names[$agent] + "? [y/N]")).Trim()
            $wanted = @("y", "yes") -contains $reply.ToLower()
        }
        if ($wanted) {
            Say ("Connecting " + $names[$agent] + " ...")
            $line = $commands[$agent]
            if (Run $line[0] $line[1..($line.Count - 1)]) { $done += $agent } else { $left += $agent }
        } else {
            $left += $agent
        }
    }

    # 4. First run.
    Say ""
    if ((-not $DryRun) -and (($rh -ne "repohunter") -or (Have "repohunter"))) {
        & $rh doctor | Out-Host
        Say ""
    }
    Say "RepoHunter is installed. First things to try:"
    Say "  repohunter fastapi/fastapi           is this repo worth adopting? GO, MAYBE or SKIP"
    Say "  repohunter scan <owner/repo>         safety scan before an agent reads it"
    Say "  repohunter guard pip install <name>  check a package name before it installs"
    Say "  repohunter explore                   3-D map of the repo you are in"
    Say "  repohunter help                      every command"
    Say ""
    foreach ($agent in $done) {
        Say ($names[$agent] + ": connected. Ask it to check a repo before it builds or installs.")
    }
    foreach ($agent in $left) {
        if ($commands.ContainsKey($agent)) {
            Say ($names[$agent] + ": found. To connect it:  " + ($commands[$agent] -join " "))
        } else {
            Say ($names[$agent] + ": found. One click to connect:  https://repohunter.dev/install")
        }
    }
    if ($agents.Count -eq 0) {
        Say "No AI agent found on this machine. To connect one later:  https://repohunter.dev/install"
    }
    if ((-not $DryRun) -and (-not (Have "repohunter"))) {
        Say ""
        Say "repohunter is not on your PATH yet. Run:  $pathHint   then open a new terminal."
        Say "Until then it is at: $rh"
    }

    # 5. Offer one run.
    $target = $Try
    $inCheckout = $false
    if (Have "git") {
        & git rev-parse --show-toplevel *> $null
        $inCheckout = ($LASTEXITCODE -eq 0)
    }
    if ((-not $target) -and (CanAsk)) {
        Say ""
        if ($inCheckout) {
            $reply = (Read-Host "Scan the checkout you are in now? It is read here and nothing is uploaded. [Y/n]").Trim()
            if (@("", "y", "yes") -contains $reply.ToLower()) { $target = "." }
        }
        if (-not $target) {
            $target = (Read-Host "Check a public repo now? Type owner/repo, or press Enter to skip").Trim()
        }
    }
    if (-not $target) { return }
    Say ""
    if ($target -eq ".") {
        if (-not $inCheckout) { Say "Not inside a Git checkout, so there is nothing local to scan."; return }
        $top = (& git rev-parse --show-toplevel | Select-Object -First 1)
        [void](Run $rh @("scan", "--repo", $top))
    } elseif ($target -match '^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9._-]+$') {
        [void](Run $rh @($target))
    } else {
        Say "'$target' is not owner/repo. Skipped. Later:  repohunter <owner/repo>"
    }
}

# No `exit` on the piped path: under `irm | iex` it would close the person's terminal.
try {
    Install-RepoHunter -Method $Method -Version $Version -Connect $Connect -Try $Try `
        -Yes ([bool]$Yes -or [bool]$env:REPOHUNTER_YES) -DryRun ([bool]$DryRun -or [bool]$env:REPOHUNTER_DRY_RUN)
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($MyInvocation.MyCommand.Path) { exit 1 }
}
