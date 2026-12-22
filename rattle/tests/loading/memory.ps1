# Copyright 2026 Qubitpage
# SPDX-License-Identifier: Apache-2.0
# memory.ps1 PROGRAM OUT: runs a program on Windows as its debugger, and writes what is in its memory once Windows has loaded it, before its first
# instruction, to OUT.before, and after it has filled in its pointers to OUT.after. `loaded.py PROGRAM` has to have written PROGRAM.plan.
param([string]$Program, [string]$Out)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Runtime.InteropServices; using System.Text; using System.Collections.Generic;
public static class Memory {
  [StructLayout(LayoutKind.Sequential)] struct Startup { public int cb; public IntPtr a, b, c; public int x, y, w, h, cx, cy, f, flags; public short s, r; public IntPtr r2, i, o, e; }
  [StructLayout(LayoutKind.Sequential)] struct Info { public IntPtr process, thread; public int pid, tid; }
  [StructLayout(LayoutKind.Sequential)] struct Region { public IntPtr at, whole; public int first, partition; public IntPtr size; public int state, protect, type; }
  [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)] static extern bool CreateProcess(string name, StringBuilder line, IntPtr a, IntPtr b, bool inherit, int flags, IntPtr env, string folder, ref Startup s, out Info i);
  [DllImport("kernel32", SetLastError = true)] static extern bool WaitForDebugEvent(byte[] e, int ms);
  [DllImport("kernel32", SetLastError = true)] static extern bool ContinueDebugEvent(int pid, int tid, uint status);
  [DllImport("kernel32", SetLastError = true)] static extern bool ReadProcessMemory(IntPtr p, IntPtr at, byte[] b, IntPtr n, out IntPtr got);
  [DllImport("kernel32", SetLastError = true)] static extern bool WriteProcessMemory(IntPtr p, IntPtr at, byte[] b, IntPtr n, out IntPtr got);
  [DllImport("kernel32", SetLastError = true)] static extern bool FlushInstructionCache(IntPtr p, IntPtr at, IntPtr n);
  [DllImport("kernel32", SetLastError = true)] static extern IntPtr VirtualQueryEx(IntPtr p, IntPtr at, out Region r, IntPtr n);
  [DllImport("kernel32", SetLastError = true)] static extern bool TerminateProcess(IntPtr p, int code);
  [DllImport("kernel32", CharSet = CharSet.Unicode)] static extern IntPtr LoadLibrary(string n);
  [DllImport("kernel32", CharSet = CharSet.Ansi)] static extern IntPtr GetProcAddress(IntPtr m, string n);
  static void Save(IntPtr p, long at, int image, string file, string imports) {
    var all = new byte[image]; var rights = new List<string>(); IntPtr got;
    for (int k = 0; k < image; k += 4096) {
      Region r; VirtualQueryEx(p, (IntPtr)(at + k), out r, (IntPtr)Marshal.SizeOf(typeof(Region))); var page = new byte[4096]; string s = "";
      if (r.state == 0x1000 && ReadProcessMemory(p, (IntPtr)(at + k), page, (IntPtr)4096, out got)) {
        Buffer.BlockCopy(page, 0, all, k, 4096); int f = r.protect & 0xff; s = f == 2 ? "r" : f == 4 ? "rw" : f == 8 ? "rc" : f == 0x20 ? "rx" : f == 0x40 ? "rwx" : f == 0x80 ? "rcx" : "?" + f;
      }
      rights.Add("\"" + s + "\"");
    }
    File.WriteAllBytes(file, all); File.WriteAllText(file + ".json", "{\"base\": " + at + ", \"rights\": [" + String.Join(", ", rights) + "], \"imports\": {" + imports + "}}");
  }
  public static string Run(string program, string output, int image, int after, string[] slots, string[] dlls, string[] names) {
    // The system's own DLLs are at the same place in every process until the machine starts again.
    var found = new List<string>();
    for (int k = 0; k < slots.Length; k++) found.Add("\"" + slots[k] + "\": [" + (long)GetProcAddress(LoadLibrary(dlls[k]), names[k]) + "]");
    string imports = String.Join(", ", found);
    var s = new Startup(); s.cb = Marshal.SizeOf(typeof(Startup)); Info i; if (!CreateProcess(program, new StringBuilder("\"" + program + "\""), IntPtr.Zero, IntPtr.Zero, false, 2, IntPtr.Zero, null, ref s, out i)) throw new Exception("it doesn't start: " + Marshal.GetLastWin32Error());
    long at = 0; bool isLoaded = false; var e = new byte[176]; var old = new byte[1]; IntPtr got;
    while (WaitForDebugEvent(e, 20000)) {
      int code = BitConverter.ToInt32(e, 0), pid = BitConverter.ToInt32(e, 4), tid = BitConverter.ToInt32(e, 8); uint answer = 0x00010002;
      if (code == 3) at = BitConverter.ToInt64(e, 16 + 24);
      if (code == 5) return "it ended first";
      if (code == 1) {
        uint what = BitConverter.ToUInt32(e, 16); long where = BitConverter.ToInt64(e, 16 + 16);
        if (what == 0x80000003 && !isLoaded) {
          isLoaded = true; Save(i.process, at, image, output + ".before", imports); ReadProcessMemory(i.process, (IntPtr)(at + after), old, (IntPtr)1, out got);
          if (!WriteProcessMemory(i.process, (IntPtr)(at + after), new byte[] { 0xcc }, (IntPtr)1, out got)) throw new Exception("no breakpoint"); FlushInstructionCache(i.process, (IntPtr)(at + after), (IntPtr)1);
        } else if (what == 0x80000003 && where == at + after) {
          WriteProcessMemory(i.process, (IntPtr)(at + after), old, (IntPtr)1, out got); Save(i.process, at, image, output + ".after", imports); TerminateProcess(i.process, 0); return "at 0x" + at.ToString("x");
        } else answer = 0x80010001;
      }
      ContinueDebugEvent(pid, tid, answer);
    }
    return "no event";
  }
}
'@
$plan = Get-Content "$Program.plan" | ConvertFrom-Json
$slots = @(); $dlls = @(); $names = @()
foreach ($it in $plan.imports.PSObject.Properties) { $slots += $it.Name; $dlls += $it.Value[0]; $names += $it.Value[1] }
"$Program`: " + [Memory]::Run((Resolve-Path $Program), (Join-Path (Get-Location) $Out), $plan.image, $plan.after, $slots, $dlls, $names) + ", " + [Environment]::OSVersion.VersionString
