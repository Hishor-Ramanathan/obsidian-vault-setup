---
name: see-screen
description: Take a screenshot of the owner's whole screen (all monitors) and look at it. Use when the owner says "look at my screen", "what am I seeing", "see this", or when the overseer needs to know what is in front of him right now. Windows only.
---

# See screen

Run this in the PowerShell tool (inline, not as a `.ps1` file: running a script with
`-ExecutionPolicy Bypass` is blocked by the permission classifier), then `Read` the printed path.

```powershell
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
# Without this, a scaled display (125 %, 150 %) is captured cropped
Add-Type -Name Dpi -Namespace Win32 -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[void][Win32.Dpi]::SetProcessDPIAware()
$screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bitmap = New-Object System.Drawing.Bitmap $screen.Width, $screen.Height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($screen.Left, $screen.Top, 0, 0, $bitmap.Size)
$out = Join-Path $env:TEMP "claude-screen.png"
$bitmap.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose(); $bitmap.Dispose()
$out
```

- Only when asked or when the overseer genuinely needs it. The screen can show private
  things (mail, journal, passwords): describe only what the task needs, never quote secrets.
- Delete the file when done: `Remove-Item "$env:TEMP\claude-screen.png"`.
- A page in Chrome is sharper through the claude-in-chrome screenshot; use this for
  everything else (herdr, Obsidian, other apps).
