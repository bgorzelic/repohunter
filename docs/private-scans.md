# Scan a local or private repository

RepoHunter 0.13.0 · December 21, 2026

## Scan in a browser

Open [Connect GitHub](https://repohunter.dev/connect) and choose a source you have permission to review.

- **Local folder** works offline after the page loads. Choose only the project folder. The picker shares the file list with the tab, including untracked or ignored files. You can also select individual files. The scanner treats these as top-level files.
- **Public GitHub** takes a GitHub repository link or owner/name. It needs no login.
- **Private GitHub** takes the same input. Install [RepoHunter Scanner](https://github.com/apps/repohunter-scanner/installations/new) with read-only Contents and Metadata on just the selected repository. Click **Connect GitHub**. Enter the code from this tab only at [GitHub device sign-in](https://github.com/login/device). Confirm the app name and return to the preview.

Review the list, then choose **Scan listed files**. This quick check covers setup text and agent instructions. It checks up to 40 GitHub files or 200 local files of at most 300,000 bytes each. It lists matching paths, line numbers and next steps without showing source excerpts. It omits many file types and does not cover every CLI check. Zero matches cannot establish safety.

### Browser sign-in decision · December 21, 2026

GitHub’s device endpoints do not accept direct cross-origin browser reads. A same-origin Pages function exchanges the device code, briefly handles the access token and returns it to the tab. It does not persist tokens, forward refresh credentials or request repository files. The browser requests file metadata and selected contents directly from GitHub with caching disabled. The app grant can allow reading more files than the scan selects. Choose the smallest installation scope.

To bypass the sign-in service, use **Keep the token off RepoHunter’s servers** with a short-lived, fine-grained token restricted to this repository and read-only Contents and Metadata. Or unzip a GitHub download and use Local folder. The browser scanner has no analytics or persistent scan history. Clear results or leave the page to release the scan. GitHub grants remain until revoked or expired. [Manage installations](https://github.com/settings/installations) and [review authorized apps](https://github.com/settings/apps/authorizations). Site hosting and GitHub can still see ordinary request metadata.

## Use the command line

Use a checkout you control or a GitHub repository you have permission to review. For both commands, the scanner runs on your own computer. You need Git and [uv](https://docs.astral.sh/uv/) for the local example. To install once, run `uv tool install repohunter==0.13.0` and use `repohunter` in place of `uvx --from repohunter==0.13.0 repohunter` below.

## I have the files on my computer

Open a terminal in the Git repository root and run

```sh
uvx --from repohunter==0.13.0 repohunter scan --repo . --full
```

Replace the dot with a quoted path to use another checkout. The scanner checks the current files on disk that Git tracks, including changes since the last commit. Save editor changes first. Untracked files are excluded. Missing files or symlinks in scope produce an incomplete result. No repository host, AI provider or RepoHunter server is contacted by this local scan. The package installer may need the internet and cache the tool itself.

## The repository is on GitHub

1. [Install RepoHunter Scanner](https://github.com/apps/repohunter-scanner/installations/new) on the account that owns the repository. Choose **Only select repositories** and select the ones you need. The app requests Contents and Metadata read access. An organization may require owner approval.
2. Replace `OWNER/REPO` below. Run in an interactive terminal. You do not need a clone or a personal token.

```sh
uvx --from repohunter==0.13.0 repohunter scan --github-app OWNER/REPO --full
```

3. Visit [github.com/login/device](https://github.com/login/device). Enter only the code printed in your own terminal for this run. Check that GitHub names **RepoHunter Scanner** and the right account. Approve there. Use Ctrl-C to cancel.
4. Read the results in the terminal. The CLI pins the default branch to a commit, requests the tree and fetches eligible file blobs directly from GitHub over HTTPS. If access fails, check your account, organization approval and the app's repository selection. No silent fallback to a personal token or anonymous lookup occurs.

The GitHub installation controls which private repositories the app can access. A user must also have their own access. Installing the app is separate from signing in. The command scans one named target. The app permission covers contents across the repositories you grant, so limit installation scope. Remove the installation or change selected repositories in [GitHub installations](https://github.com/settings/installations). Manage your user authorization in [Authorized GitHub Apps](https://github.com/settings/apps/authorizations). For an organization, ask the installation owner if those settings are unavailable.

## Scope and privacy

Both commands examine eligible documentation, install scripts and agent instructions for text patterns. They do not execute those scripts. A repeated installation example can produce several raw findings in one concern. No matches means only that these checks found none. It does not certify the software. Without `--full` the quick scan limits file counts and text length. Full scans still skip files over 300 KB. An exit status of 0 indicates complete processing, including when findings exist. Status 1 means incomplete and 2 means input, access or setup failure.

Neither mode saves a content cache, a report, an access token or refresh credentials. No repository content is sent to RepoHunter servers or models. The GitHub flow uses an expiring token in process memory. Closing the CLI does not revoke the GitHub installation or underlying authorization. GitHub may retain access records. Terminal scrollback, command history, system logs and redirected output can include names and findings. Treat the output as private. Add `--json` for structured results without source excerpts.

To create an offline 3D investigation instead, run `repohunter investigate --repo . -o review.html` in the checkout. This deliberately saves a separate HTML file containing paths and metadata. Keep it out of version control. The browser's [private lookup](https://repohunter.dev/r#private) offers metadata only.

[GitHub's CLI device-flow guide](https://docs.github.com/en/apps/creating-github-apps/writing-code-for-a-github-app/building-a-cli-with-a-github-app) explains the authorization process.
