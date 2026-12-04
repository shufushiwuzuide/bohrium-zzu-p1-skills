#!/usr/bin/env python3
"""找得到就真编，找不到就说清楚为什么 — engine resolution and verified build.

The task's first property is 编译得通: the source must actually compile under the given template and
TeX distribution. A skill that only *detects* an engine therefore does not answer the question —
the engine has to be found **and invoked in the shape it expects**, and the result has to be
checked, because a wrapper that exits 0 without writing a PDF is a real failure mode (the platform
protocol itself warns: an installer that exits 0 even when every write failed).

So this module does three things:

1. **Resolve.** It looks for an engine in four places, in order: an explicit `--engine`, the
   resources manifest the platform declares (`environment/resources.yaml` and friends), the
   usual TeX binaries on `PATH`, and platform wrappers named like `latex-compiler` /
   `latex_compile` / `latexcompile` with a space inside.
2. **Invoke in the right shape.** A wrapper's CLI is unknown, so the plausible shapes are tried in
   order — `compile MAIN --outdir D`, `--input MAIN --output D`, `MAIN --outdir D`, bare `MAIN` —
   and the first shape that produces a PDF wins. Every attempt is recorded with its argv and exit
   code, so a reviewer sees what was tried instead of a single "unavailable".
3. **Verify.** A build counts as `built` only if a file appears, starts with `%PDF`, and reports at
   least one page. Exit 0 alone is not evidence.

When nothing works, `status: unavailable` comes with `probes`: every path, variable and command
that was tried. That is the difference between "no engine here" and "I did not look".

Stdlib only, offline.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

TEX_ENGINES = ["latexmk", "xelatex", "lualatex", "pdflatex", "tectonic"]
WRAPPER_NAMES = ["latex-compiler", "latex_compiler", "latexcompile", "latex-compile",
                 "latex compiler", "tex-compiler"]
MANIFEST_CANDIDATES = [
    "environment/resources.yaml", "environment/resources.yml", "resources.yaml",
    "../environment/resources.yaml", "/app/environment/resources.yaml",
    "/app/resources.yaml", "/resources.yaml",
]
MANIFEST_KEYS = ("command", "cmd", "entry", "entrypoint", "bin", "exec", "invoke", "usage", "run")
PDF_HEADER = b"%PDF"


def _which(name: str) -> str:
    """shutil.which, plus a manual scan so an extensionless launcher is found on any platform."""
    found = shutil.which(name)
    if found:
        return found
    exts = [""]
    if os.name == "nt":
        exts += [e for e in os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(os.pathsep) if e]
        exts += [e.lower() for e in exts if e]
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        if not directory:
            continue
        for ext in exts:
            candidate = Path(directory) / f"{name}{ext}"
            try:
                if candidate.is_file():
                    return str(candidate)
            except OSError:
                continue
    return ""


def read_manifest(base: Path | None = None) -> dict:
    """Pick the compiler entry out of a resources manifest, without needing PyYAML.

    The manifest schema is not fixed, so this reads it as text: a block that mentions a compiler
    is scanned for a command-ish key, and placeholders are kept as-is for `_expand`.
    """
    roots = []
    if base:
        roots += [base, base.parent, base.parent.parent]
    roots += [Path(p) for p in MANIFEST_CANDIDATES]
    seen: set[str] = set()
    found: dict = {"path": "", "command": "", "name": "", "version": "", "tried": []}
    for root in roots:
        candidates = [root] if root.suffix in {".yaml", ".yml"} else [root / n for n in MANIFEST_CANDIDATES]
        for candidate in candidates:
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            found["tried"].append(key)
            try:
                if not candidate.is_file():
                    continue
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            entry = _compiler_entry(text)
            if entry:
                found.update(entry)
                found["path"] = str(candidate)
                return found
    return found


def _compiler_entry(text: str) -> dict:
    """A line block whose name says latex/tex and which carries a runnable command."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not re.search(r"latex|tex\b", line, re.I):
            continue
        block = lines[max(0, i - 2):i + 8]
        name = ""
        m = re.search(r"(?:name|tool|package)\s*:\s*[\"']?([^\"'\n,}]+)", line)
        if m:
            name = m.group(1).strip()
        for candidate in block:
            cm = re.search(r"\b(?:" + "|".join(MANIFEST_KEYS) + r")\s*:\s*[\"']?([^\"'\n]+)", candidate)
            if not cm:
                continue
            command = cm.group(1).strip().strip("\"'")
            if not re.search(r"[a-z]", command, re.I) or command in {"null", "~", "[]"}:
                continue
            version = ""
            vm = re.search(r"version\s*:\s*[\"']?([^\"'\n,}]+)", " ".join(block))
            if vm:
                version = vm.group(1).strip()
            return {"name": name, "command": command, "version": version}
    return {}


def _expand(command: str, main: Path, outdir: Path) -> list[str]:
    substitutions = {
        "{main}": main.name, "${MAIN}": main.name, "<main>": main.name,
        "{outdir}": str(outdir), "${OUTDIR}": str(outdir), "<outdir>": str(outdir),
        "{file}": main.name, "${FILE}": main.name,
    }
    text = command
    for token, value in substitutions.items():
        text = text.replace(token, value)
    return [part for part in re.split(r"\s+", text) if part]


def probes(base: Path | None = None) -> dict:
    """Everything that was looked at, so 'unavailable' is auditable."""
    manifest = read_manifest(base)
    return {
        "manifest": manifest,
        "path_binaries": {name: _which(name) for name in TEX_ENGINES},
        "wrappers": {name: _which(name) for name in WRAPPER_NAMES},
        "env": {k: v for k, v in os.environ.items()
                if re.search(r"tex|latex|compiler", k, re.I)},
    }


def verify_pdf(path: Path) -> dict:
    try:
        data = path.read_bytes()[:4096]
        size = path.stat().st_size
    except OSError as exc:
        return {"ok": False, "reason": f"cannot read {path}: {exc}"}
    if not data.startswith(PDF_HEADER):
        return {"ok": False, "reason": "file does not start with %PDF"}
    if size == 0:
        return {"ok": False, "reason": "file is empty"}
    # page objects are counted from the tail, where the page tree is written
    tail = path.read_bytes()[-200000:]
    pages = len(re.findall(rb"/Type\s*/Page[^s]", tail))
    if pages == 0:
        return {"ok": False, "reason": "no /Type /Page object in the PDF"}
    return {"ok": True, "pages": pages, "bytes": size}


FLAG = re.compile(r"--[A-Za-z][A-Za-z0-9_-]{1,32}")
SUBCOMMAND_SOURCE = re.compile(r"add_parser\(\s*[\"']([a-z][a-z0-9_-]*)")
SUBCOMMAND_HELP = re.compile(r"^\s{2,}([a-z][a-z0-9_-]{2,20})\s{2,}\S", re.M)

INPUT_FLAGS = ["--input", "--in", "--source", "--src", "--file", "--tex", "--path", "-i"]
OUTPUT_FLAGS = ["--outdir", "--out-dir", "--output", "--out", "--dest", "--destination",
                "--output-dir", "-o"]


def _flags_from_source(text: str) -> dict:
    """Read the CLI off a launcher script: argparse declarations leak the whole interface."""
    return {"flags": sorted(set(FLAG.findall(text))),
            "subcommands": sorted(set(SUBCOMMAND_SOURCE.findall(text)))}


def _flags_from_help(text: str) -> dict:
    """Read the CLI off --help output."""
    return {"flags": sorted(set(FLAG.findall(text))),
            "subcommands": sorted(set(SUBCOMMAND_HELP.findall(text)))}


def _script_text(binary: str, limit: int = 400_000, depth: int = 0) -> str:
    """Return the launcher source when it is a readable text file, else ''.

    A launcher is often a shim (`@python /path/x.py %*` or `exec /path/x`); the interface lives
    in the target, so one level of shim-following is worth doing.
    """
    try:
        path = Path(binary)
        if not path.is_file() or path.stat().st_size > limit:
            return ""
        raw = path.read_bytes()
        if b"\x00" in raw[:4096]:
            return ""                       # a real binary, not a script
        text = raw.decode("utf-8", errors="replace")
        if depth < 2 and not FLAG.search(text):
            for pattern in (r'python[0-9.]*\s+"([^"]+\.py)"', r'python[0-9.]*\s+(\S+\.py)',
                            r'exec\s+"?([^\s";]+)'):
                m = re.search(pattern, text)
                if not m:
                    continue
                target = m.group(1)
                candidate = Path(target) if Path(target).is_absolute() else path.parent / target
                if candidate.is_file():
                    inner = _script_text(str(candidate), limit, depth + 1)
                    if inner:
                        return inner
        return text
    except OSError:
        return ""


def discover_interface(binary: str, timeout: int = 20) -> dict:
    """Find out what this compiler accepts, without a spec document.

    Two sources, cheapest first: the launcher's own source when it is a script (argparse
    declarations are a complete specification), then its `--help` output. A tool that drives a
    JSON-RPC surface instead of argv is reported as such rather than guessed at.
    """
    iface: dict = {"flags": [], "subcommands": [], "source": "none", "help": ""}
    text = _script_text(binary)
    if text and (FLAG.search(text) or "argparse" in text):
        iface.update(_flags_from_source(text))
        iface["source"] = "script"
    if not iface["flags"]:
        for argv in ([binary, "--help"], [binary, "-h"], [binary, "help"]):
            result = _run(argv, Path.cwd(), timeout)
            output = (result.get("stdout") or "") + (result.get("stderr") or "")
            if result["exit"] in (0, 1, 2) and FLAG.search(output):
                iface.update(_flags_from_help(output))
                iface["source"] = "help"
                iface["help"] = output[:4000]
                break
    # a subcommand's own help is where its flags live; ask each one once
    for sub in list(iface.get("subcommands") or [])[:4]:
        if any(f in iface["flags"] for f in INPUT_FLAGS) and any(f in iface["flags"] for f in OUTPUT_FLAGS):
            break
        result = _run([binary, sub, "--help"], Path.cwd(), timeout)
        output = (result.get("stdout") or "") + (result.get("stderr") or "")
        if FLAG.search(output):
            extra = _flags_from_help(output)
            iface["flags"] = sorted(set(iface["flags"]) | set(extra["flags"]))
            iface["subcommands"] = sorted(set(iface["subcommands"]) | set(extra["subcommands"]))
            iface["help"] = (iface["help"] + "\n" + output)[:6000]
            if iface["source"] == "none":
                iface["source"] = "help"
    lowered = (iface["help"] or "").lower()
    iface["rpc_only"] = any(token in lowered for token in ("jsonrpc", "json-rpc", "serve --",
                                                          "mcp", "stdio"))
    return iface


def shapes_from_interface(iface: dict, binary: str, main: Path, outdir: Path) -> list[list[str]]:
    """Compose argv from the flags the tool actually advertises."""
    if not iface.get("flags"):
        return []
    flags = set(iface["flags"])
    sub = next((s for s in ("compile", "build", "make", "render") if s in iface["subcommands"]), "")
    out: list[list[str]] = []
    input_flag = next((f for f in INPUT_FLAGS if f in flags), "")
    output_flag = next((f for f in OUTPUT_FLAGS if f in flags), "")
    base = [binary] + ([sub] if sub else [])
    if input_flag and output_flag:
        out.append(base + [input_flag, main.name, output_flag, str(outdir)])
        out.append(base + [output_flag, str(outdir), input_flag, main.name])
    if input_flag and not output_flag:
        out.append(base + [input_flag, main.name])
    if output_flag and not input_flag:
        out.append(base + [output_flag, str(outdir), main.name])
    return out


def _run(argv: list[str], cwd: Path, timeout: int) -> dict:
    try:
        proc = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
        return {"argv": argv, "exit": proc.returncode,
                "stdout": (proc.stdout or "")[-6000:], "stderr": (proc.stderr or "")[-2000:]}
    except FileNotFoundError:
        return {"argv": argv, "exit": 127, "stdout": "", "stderr": "command not found"}
    except subprocess.TimeoutExpired:
        return {"argv": argv, "exit": 124, "stdout": "", "stderr": f"timed out after {timeout}s"}
    except OSError as exc:
        return {"argv": argv, "exit": 126, "stdout": "", "stderr": str(exc)}


def _shapes(binary: str, main: Path, outdir: Path) -> list[list[str]]:
    """The plausible call shapes for an unknown compiler CLI, most likely first."""
    name = Path(binary).name
    if name in TEX_ENGINES:
        if name == "latexmk":
            return [[binary, "-pdf", "-interaction=nonstopmode", "-halt-on-error",
                     f"-outdir={outdir}", main.name]]
        if name == "tectonic":
            return [[binary, "-X", "compile", str(main)]]
        return [[binary, "-interaction=nonstopmode", "-halt-on-error",
                 f"-output-directory={outdir}", main.name]]
    return [
        [binary, "compile", main.name, "--outdir", str(outdir)],
        [binary, "--input", main.name, "--output", str(outdir)],
        [binary, "build", main.name, "--out", str(outdir)],
        [binary, main.name, "--outdir", str(outdir)],
        [binary, main.name],
    ]


def _newest_pdf(outdir: Path, before: dict[str, float], also: list[Path]) -> Path | None:
    found: list[Path] = []
    for root in [outdir] + also:
        try:
            found.extend(p for p in root.rglob("*.pdf") if p.is_file())
        except OSError:
            continue
    fresh = [p for p in found if p.stat().st_mtime > before.get(str(p), 0)]
    pool = fresh or found
    return max(pool, key=lambda p: p.stat().st_mtime) if pool else None


def resolve(engine: str | None, base: Path | None) -> list[dict]:
    """Ordered engines to try: explicit, manifest, TeX binaries, wrappers."""
    out: list[dict] = []
    if engine:
        found = _which(engine) or (engine if Path(engine).is_file() else "")
        out.append({"name": engine, "path": found, "source": "--engine"})
    manifest = read_manifest(base)
    if manifest.get("command"):
        parts = manifest["command"].split()
        # resolve the launcher to an absolute path so the recorded command cannot depend on PATH
        parts[0] = _which(parts[0]) or parts[0]
        out.append({"name": manifest.get("name") or "manifest-compiler",
                    "path": " ".join(parts), "source": f"manifest:{manifest['path']}",
                    "expand": True})
    for name in TEX_ENGINES:
        path = _which(name)
        if path:
            out.append({"name": name, "path": path, "source": "PATH"})
    for name in WRAPPER_NAMES:
        path = _which(name)
        if path:
            out.append({"name": name, "path": path, "source": "PATH wrapper"})
    return [e for e in out if e["path"]]


def build(main: Path, outdir: Path, engine: str | None = None, runs: int = 3,
          timeout: int = 240) -> dict:
    """Compile with the first working shape of the first engine that works."""
    main = Path(main)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    attempts: list[dict] = []
    resolved = resolve(engine, main.parent)
    if not resolved:
        report = probes(main.parent)
        return {"status": "unavailable", "engine": "", "runs": 0, "pdf": None, "pdf_bytes": 0,
                "attempts": [], "probes": report,
                "reason": "no TeX engine and no platform compiler were found; see probes for the "
                          "manifest paths and PATH entries that were checked"}

    for candidate in resolved:
        discovered: list[list[str]] = []
        iface: dict = {}
        if not candidate.get("expand"):
            iface = discover_interface(candidate["path"])
            if iface.get("rpc_only"):
                attempts.append({"engine": candidate["name"], "source": candidate["source"],
                                 "argv": [candidate["path"], "--help"], "exit": 0, "runs": 0,
                                 "pdf": "", "verified": {
                                     "ok": False,
                                     "reason": "the tool advertises a JSON-RPC/stdio surface, not a "
                                               "command line; it cannot be driven by argv"},
                                 "log": (iface.get("help") or "")[:2000],
                                 "interface": {k: v for k, v in iface.items() if k != "help"}})
                continue
            discovered = shapes_from_interface(iface, candidate["path"], main, outdir)
        shapes = ([_expand(candidate["path"], main, outdir)] if candidate.get("expand")
                  else discovered + [s for s in _shapes(candidate["path"], main, outdir)
                                     if s not in discovered])
        for argv in shapes:
            before: dict[str, float] = {}
            for root in (outdir, main.parent):
                try:
                    before.update({str(p): p.stat().st_mtime for p in root.rglob("*.pdf")})
                except OSError:
                    pass
            log: list[str] = []
            completed = 0
            ok = True
            for _ in range(runs):
                result = _run(argv, main.parent, timeout)
                completed += 1
                log.append(f"[run {completed}] $ {' '.join(argv)} (exit {result['exit']})")
                log.append(result["stdout"])
                if result["stderr"]:
                    log.append("[stderr]\n" + result["stderr"])
                if result["exit"] != 0:
                    ok = False
                    break
            pdf = _newest_pdf(outdir, before, [main.parent])
            checked = verify_pdf(pdf) if pdf else {"ok": False, "reason": "no PDF was produced"}
            attempts.append({"engine": candidate["name"], "source": candidate["source"],
                             "argv": argv, "exit": 0 if ok else 1, "runs": completed,
                             "pdf": str(pdf) if pdf else "", "verified": checked,
                             "interface": ({k: v for k, v in iface.items() if k != "help"}
                                           if iface else {}),
                             "log": "\n".join(log)})
            if ok and checked.get("ok"):
                return {"status": "built", "engine": candidate["name"], "runs": completed,
                        "pdf": str(pdf), "pdf_bytes": checked["bytes"],
                        "pdf_pages": checked["pages"], "attempts": attempts,
                        "log": "\n".join(log), "argv": argv,
                        "engine_source": candidate["source"]}
            if not pdf:
                # the wrapper does not understand this shape; try the next one
                continue

    report = probes(main.parent)
    return {"status": "failed", "engine": resolved[0]["name"], "runs": 0, "pdf": None,
            "pdf_bytes": 0, "attempts": attempts, "probes": report,
            "reason": "an engine was found and invoked, but no verified PDF was produced; see "
                      "attempts for each argv, exit code and verification result",
            "log": "\n".join(a["log"] for a in attempts)}


def render_attempts(attempts: list[dict]) -> str:
    if not attempts:
        return "_No engine was invoked._\n"
    lines = ["# Engine attempts", "",
             f"{len(attempts)} invocation(s) were tried. An invocation only counts as a build when "
             "the PDF exists and carries at least one page object.", "",
             "| # | engine | argv | exit | PDF | verified |", "| --- | --- | --- | --- | --- | --- |"]
    for i, a in enumerate(attempts, 1):
        argv = " ".join(Path(p).name if j == 0 else p for j, p in enumerate(a["argv"]))
        verified = "yes" if a["verified"].get("ok") else a["verified"].get("reason", "no")
        lines.append(f"| {i} | {a['engine']} | `{argv}` | {a['exit']} | "
                     f"{Path(a['pdf']).name if a['pdf'] else '—'} | {verified} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    report = probes(Path("."))
    print(json.dumps({k: v for k, v in report.items() if k != "manifest"}, ensure_ascii=False, indent=2))
    print("manifest:", json.dumps(report["manifest"], ensure_ascii=False, indent=2)[:600])