"""The real logos of the owner's apps, read from Windows itself."""

import base64
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from mars.assistant import apps

# Asks the Windows shell for the same picture the Start menu shows.
SCRIPT = r'''
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @"
using System; using System.Drawing; using System.Drawing.Imaging; using System.Runtime.InteropServices;
public static class Logo {
  [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("bcc18b79-ba16-442f-80c4-8a59c30c463b")]
  interface IFactory { [PreserveSig] int GetImage(SIZE size, int flags, out IntPtr bitmap); }
  [StructLayout(LayoutKind.Sequential)] public struct SIZE { public int cx, cy; }
  [StructLayout(LayoutKind.Sequential)] public struct BITMAP { public int type, width, height, stride; public short planes, bits; public IntPtr data; }
  [StructLayout(LayoutKind.Sequential)] public struct HEADER { public int size, width, height; public short planes, bits; public int a, b, c, d, e, f; }
  [StructLayout(LayoutKind.Sequential)] public struct SECTION { public BITMAP bm; public HEADER header; public int r, g, bl; public IntPtr section; public int offset; }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHCreateItemFromParsingName(string path, IntPtr context, [In] ref Guid id, [MarshalAs(UnmanagedType.Interface)] out IFactory item);
  [DllImport("gdi32.dll")] static extern int GetObject(IntPtr handle, int size, out SECTION section);
  [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr handle);
  public static string Png(string path) {
    Guid id = typeof(IFactory).GUID; IFactory factory; IntPtr handle;
    SHCreateItemFromParsingName(path, IntPtr.Zero, ref id, out factory);
    SIZE size; size.cx = 64; size.cy = 64;
    if (factory.GetImage(size, 4, out handle) != 0) return "";
    try {
      SECTION s; GetObject(handle, Marshal.SizeOf(typeof(SECTION)), out s);
      using (var view = new Bitmap(s.bm.width, s.bm.height, s.bm.stride, PixelFormat.Format32bppPArgb, s.bm.data))
      using (var copy = new Bitmap(view)) {
        if (s.header.height > 0) copy.RotateFlip(RotateFlipType.RotateNoneFlipY);
        var stream = new System.IO.MemoryStream(); copy.Save(stream, ImageFormat.Png);
        return Convert.ToBase64String(stream.ToArray());
      }
    } finally { DeleteObject(handle); }
  }
}
"@
$wanted = [Console]::In.ReadToEnd() | ConvertFrom-Json
$found = @{}
foreach ($item in $wanted.PSObject.Properties) {
  try { $found[$item.Name] = [Logo]::Png($item.Value) } catch {}
}
$found | ConvertTo-Json -Compress
'''


def sources(pinned: dict[str, str], installed: dict[str, str]) -> dict[str, str]:
    """Where Windows finds each pinned app: its Start menu entry, else its program file."""
    found = {}
    for name, target in pinned.items():
        entry = apps.find(name, installed)
        if entry:
            found[name] = f"shell:AppsFolder\\{installed[entry]}"
        elif program := shutil.which(target):
            found[name] = program
    return found


def logos(pinned: dict[str, str], cache: Path) -> dict[str, str]:
    """A PNG for each pinned app, as a data address. Apps without one keep a letter."""
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    missing = {name: target for name, target in pinned.items() if name not in saved}
    if missing and sys.platform == "win32":
        wanted = sources(missing, apps.installed())
        try:
            done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                                  input=json.dumps(wanted), capture_output=True, text=True, timeout=60,
                                  creationflags=0x08000000)
            made = json.loads(done.stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            made = {}
        saved.update({k: v for k, v in made.items() if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9+/=]{100,200000}", v)})
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(saved), encoding="utf-8")
    return {name: f"data:image/png;base64,{saved[name]}" for name in pinned if name in saved}
