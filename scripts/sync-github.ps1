<#
.SYNOPSIS
    Sync the current branch of Xore_V2 to GitHub (remote: origin).
.DESCRIPTION
    - Commits local changes with a simple note (if any), then pushes to GitHub.
    - Auto-creates the remote if it does not exist.
    - Non-interactive: never blocks on credential prompts (use tokens/credential helper).
.PARAMETER RepoPath
    Absolute path to the Xore_V2 repository.
.PARAMETER Remote
    Remote name for GitHub. Default: origin.
.PARAMETER CommitMessage
    Commit note. Default: "chore: sync Xore_V2 to GitHub".
.EXAMPLE
    .\sync-github.ps1 -CommitMessage "feat: first release"
#>
param(
    [string]$RepoPath = "D:\workspace\WorkBuddy\Xore_V2",
    [string]$Remote = "origin",
    [string]$RemoteUrl = "https://github.com/immorlizee/Xore_V2.git",
    [string]$CommitMessage = "chore: sync Xore_V2 to GitHub"
)

$ErrorActionPreference = "Stop"
$Env:GIT_TERMINAL_PROMPT = "0"
$Env:GCM_INTERACTIVE = "never"

if (-not (Test-Path (Join-Path $RepoPath ".git"))) {
    Write-Error "Not a git repository: $RepoPath"
    exit 1
}
Set-Location $RepoPath

$remotes = @(git remote)
if ($remotes -notcontains $Remote) {
    git remote add $Remote $RemoteUrl
    Write-Output "ADDED remote '$Remote' -> $RemoteUrl"
}

$status = git status --porcelain
if ($status) {
    git add -A
    git commit -m "$CommitMessage"
}

$branch = git rev-parse --abbrev-ref HEAD
git push $Remote $branch
Write-Output "OK: pushed branch '$branch' to $Remote ($RemoteUrl)."
