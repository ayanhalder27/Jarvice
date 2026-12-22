# Jarvis experimental offline kit

For local testing only. Keep the entire folder together. Use 64-bit English Windows 11 with Edge, modern Notepad, an installed English voice and working default WASAPI devices. No separate Python install, account sign-in, download, admin access or system-wide installer is needed. Use a short, writable path on a drive with at least 5 GB free for two versions. Close Jarvis before changing an installation.

From PowerShell in this kit's directory, choose a new private directory on the destination drive. Replace the example drive letter as appropriate.

```powershell
$target = 'G:\JarvisLocal'
Get-FileHash -Algorithm SHA256 .\manifest.json
.\Manage.cmd verify
.\Manage.cmd install $target
.\Manage.cmd check $target
& "$target\Jarvis.cmd" --help
```

Use only a trusted kit. Compare the manifest digest with the separately recorded build digest. File checks detect changes and corruption. The kit and bootstrap are unsigned.

## Start voice control

```powershell
& "$target\Jarvis.cmd" --overlay --model tiny --windows-voice --profile
```

Hold F8 to speak and release it to submit. Try “Find Harbor Inventory.” F12 or physical input cancels work. Press Ctrl+C in the terminal to exit. The application operates the local fixtures and its own drafts. Opt-in timing records contain task numbers and durations. The state directory also holds any explicitly saved preferences, shortcuts and scratch files.

## Maintain the installation

- To upgrade, run the new kit's install command against the same target. An existing verified build remains available for rollback.
- To return to the previous build, run `.\Manage.cmd rollback $target` and then check the installation again.
- To remove managed builds and the launcher, run `.\Manage.cmd uninstall $target`. The state folder stays intact. The installer refuses to remove modified payloads. Back up any changes and investigate the reported mismatch before proceeding.

Do not run voice.setup or pip on an installed build. Model files are included. See payload/release/NOTICES.md for open redistribution questions.
