#!/usr/bin/env python3
import argparse
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from datetime import datetime
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
HOST = Path("/media/q/STORAGE/buildroot-2025.02.17/output/host")
PREFIX = "armeb-buildroot-linux-musleabi-"
SYSROOT = HOST / PREFIX[:-1] / "sysroot"
OUTPUT = ROOT / "output"
SHARE_FILE = ROOT / ".smb-share"
SHARE_OUTPUT = "experimental/output"


def read_share():
    try:
        share = SHARE_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError as error:
        raise RuntimeError(f"SMB share is not configured; create {SHARE_FILE}") from error
    if not share.startswith("//") or "\n" in share or "\r" in share:
        raise RuntimeError(f"Invalid SMB share in {SHARE_FILE}; expected //server/share")
    return share


def run(command, cwd, env, log):
    log.write("\n$ " + shlex.join(str(part) for part in command) + "\n")
    log.flush()
    print("\n$ " + shlex.join(str(part) for part in command), flush=True)
    with subprocess.Popen(
        [str(part) for part in command], cwd=cwd, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        errors="replace", bufsize=1,
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
            log.flush()
        if process.wait():
            raise RuntimeError(f"Command failed with exit code {process.returncode}")


def target_executable(path):
    if path.is_symlink() or not path.is_file() or ".so" in path.name or not os.access(path, os.X_OK):
        return False
    with path.open("rb") as stream:
        header = stream.read(20)
    if len(header) < 20 or header[:6] != b"\x7fELF\x01\x02":
        return False
    elf_type, machine = struct.unpack(">HH", header[16:20])
    return elf_type in (2, 3) and machine == 40


def smb_quote(value):
    value = str(value)
    if any(char in value for char in ('"', "\\", "\n", "\r", ";")):
        raise RuntimeError(f"Unsupported character in SMB path: {value!r}")
    return '"' + value + '"'


def smb_command(share, command, log, allow_existing=False):
    result = subprocess.run(
        ["smbclient", share, "-N", "-c", command],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    )
    lines = result.stdout.splitlines(keepends=True)
    if allow_existing:
        lines = [line for line in lines if "NT_STATUS_OBJECT_NAME_COLLISION" not in line]
    output = "".join(lines)
    if output:
        print(output, end="", flush=True)
        log.write(output)
        log.flush()
    errors = [line for line in lines if "NT_STATUS_" in line]
    if result.returncode or errors:
        raise RuntimeError(f"SMB operation failed: {command}")


def publish(share, binaries, base, run_name, log):
    smb_command(share, "mkdir " + smb_quote(SHARE_OUTPUT), log, allow_existing=True)
    remote_root = SHARE_OUTPUT + "/" + run_name
    smb_command(share, "mkdir " + smb_quote(remote_root), log)
    made = {Path(".")}
    for binary in binaries:
        relative = binary.relative_to(base)
        for parent in reversed(relative.parent.parents):
            if parent != Path(".") and parent not in made:
                smb_command(share, "mkdir " + smb_quote(remote_root + "/" + parent.as_posix()), log)
                made.add(parent)
        if relative.parent not in made:
            smb_command(share, "mkdir " + smb_quote(remote_root + "/" + relative.parent.as_posix()), log)
            made.add(relative.parent)
        remote = remote_root + "/" + relative.as_posix()
        smb_command(share, "put " + smb_quote(binary) + " " + smb_quote(remote), log)
        message = f"SMB binary: {share}/{remote}"
        print(message, flush=True)
        log.write(message + "\n")


def main():
    parser = argparse.ArgumentParser(description="Build a C/C++ source file or Make/CMake/configure project in cross/.")
    parser.add_argument("source", help="source file or project directory within cross/")
    parser.add_argument("--system", choices=("make", "cmake", "configure", "script"), help="choose the project build system")
    parser.add_argument("--configure-arg", action="append", default=[], help="argument passed to configure, e.g. --configure-arg=--ssl")
    args = parser.parse_args()

    source = Path(args.source)
    if not source.is_absolute():
        source = ROOT / source
    source = source.resolve()
    if not source.exists() or not source.is_relative_to(ROOT) or source == ROOT or source.is_relative_to(OUTPUT):
        parser.error("source must exist inside cross/ and outside output/")
    if not source.is_file() and not source.is_dir():
        parser.error("source must be a regular file or project directory")

    output = OUTPUT / f"{source.stem}-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    output.mkdir(parents=True)
    log_path = output / "build.log"
    print(f"Build log: {log_path}", flush=True)

    try:
        with log_path.open("w", encoding="utf-8") as log:
            try:
                share = read_share()
                env = os.environ.copy()
                env["PATH"] = str(HOST / "bin") + os.pathsep + env.get("PATH", "")
                for variable, tool in {
                    "CC": "gcc", "CXX": "g++", "AR": "ar", "AS": "as",
                    "LD": "ld", "NM": "nm", "RANLIB": "ranlib",
                    "STRIP": "strip", "OBJCOPY": "objcopy",
                }.items():
                    env[variable] = str(HOST / "bin" / (PREFIX + tool))
                env["CROSS_COMPILE"] = str(HOST / "bin" / PREFIX)
                env["PKG_CONFIG"] = str(HOST / "bin" / "pkg-config")
                env["PKG_CONFIG_SYSROOT_DIR"] = str(SYSROOT)
                env["PKG_CONFIG_LIBDIR"] = os.pathsep.join(str(SYSROOT / part) for part in (
                    "usr/lib/pkgconfig", "usr/share/pkgconfig", "lib/pkgconfig",
                ))
                env.pop("PKG_CONFIG_PATH", None)
                env["LDFLAGS"] = "-static " + env.get("LDFLAGS", "")
                if not SYSROOT.is_dir() or not Path(env["CC"]).is_file():
                    raise RuntimeError(f"Buildroot compiler or sysroot not found in {HOST}")

                with tempfile.TemporaryDirectory(prefix="cross-build-") as temp:
                    work = Path(temp)
                    if source.is_file():
                        if args.system or args.configure_arg:
                            raise RuntimeError("Build-system options are only valid for project directories")
                        if source.suffix not in (".c", ".cc", ".cpp", ".cxx", ".C"):
                            raise RuntimeError("Single-file builds support .c, .cc, .cpp, .cxx and .C")
                        compiler = env["CC"] if source.suffix == ".c" else env["CXX"]
                        flags = shlex.split(env.get("CPPFLAGS", ""))
                        flags += shlex.split(env.get("CFLAGS" if source.suffix == ".c" else "CXXFLAGS", ""))
                        binary = work / source.stem
                        run([compiler, *flags, source, "-o", binary,
                             *shlex.split(env["LDFLAGS"]), *shlex.split(env.get("LDLIBS", ""))],
                            work, env, log)
                        candidates = [binary]
                        base = work
                    else:
                        project = work / "source"
                        shutil.copytree(source, project, symlinks=True)
                        before = {
                            path.relative_to(project): (path.stat().st_mtime_ns, path.stat().st_size)
                            for path in project.rglob("*") if target_executable(path)
                        }
                        has_make = any((project / name).is_file() for name in ("Makefile", "makefile", "GNUmakefile"))
                        has_cmake = (project / "CMakeLists.txt").is_file()
                        has_configure = (project / "configure").is_file()
                        systems = [name for name, present in (
                            ("make", has_make), ("cmake", has_cmake), ("configure", has_configure),
                        ) if present]
                        if args.system is None and len(systems) > 1:
                            raise RuntimeError("Project has multiple build systems; select one with --system")
                        system = args.system or (systems[0] if systems else None)
                        if args.configure_arg and system != "configure":
                            raise RuntimeError("--configure-arg requires the configure build system")
                        if system == "configure" and has_configure:
                            try:
                                run([project / "configure", "--host=" + PREFIX[:-1], *args.configure_arg],
                                    project, env, log)
                            finally:
                                config_log = project / "config.log"
                                if config_log.is_file():
                                    shutil.copy2(config_log, output / "config.log")
                                    message = f"Configure diagnostics: {output / 'config.log'}"
                                    print(message, flush=True)
                                    log.write(message + "\n")
                            has_make = any((project / name).is_file() for name in ("Makefile", "makefile", "GNUmakefile"))
                            if not has_make:
                                raise RuntimeError("configure did not generate a Makefile")
                        if system == "script" and (project / "cross-build.sh").is_file():
                            run(["/bin/sh", project / "cross-build.sh"], project, env, log)
                            base = project / "dist"
                            if not base.is_dir():
                                raise RuntimeError("cross-build.sh did not create a dist directory")
                        elif system in ("make", "configure") and has_make:
                            tools = [f"{name}={env[name]}" for name in (
                                "CC", "CXX", "AR", "AS", "LD", "NM", "RANLIB", "STRIP", "OBJCOPY", "CROSS_COMPILE",
                            )]
                            run(["make", "-B", *tools], project, env, log)
                            base = project
                        elif system == "cmake" and has_cmake:
                            base = work / "cmake-build"
                            cmake = HOST / "bin" / "cmake"
                            toolchain = HOST / "share" / "buildroot" / "toolchainfile.cmake"
                            run([cmake, "-S", project, "-B", base, f"-DCMAKE_TOOLCHAIN_FILE={toolchain}"], work, env, log)
                            run([cmake, "--build", base], work, env, log)
                        else:
                            raise RuntimeError("No matching Makefile, CMakeLists.txt, configure or cross-build.sh found")
                        candidates = sorted(
                            path for path in base.rglob("*")
                            if "CMakeFiles" not in path.relative_to(base).parts
                            and target_executable(path)
                            and (base != project or before.get(path.relative_to(base)) != (
                                path.stat().st_mtime_ns, path.stat().st_size
                            ))
                        )
                    if not candidates or not all(target_executable(path) for path in candidates):
                        raise RuntimeError("No big-endian ARM executable was produced; check the build commands and compiler settings")
                    for candidate in candidates:
                        relative = candidate.relative_to(base)
                        destination = output / "bin" / relative
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(candidate, destination)
                        message = f"Binary: {destination}"
                        print(message, flush=True)
                        log.write(message + "\n")
                    publish(share, candidates, base, output.name, log)
                print("Build succeeded.", flush=True)
                log.write("Build succeeded.\n")
            except (OSError, RuntimeError, ValueError, shutil.Error) as error:
                message = f"Build failed: {error}"
                print(message, file=sys.stderr, flush=True)
                log.write(message + "\n")
                return 1
    except OSError as error:
        print(f"Cannot write build log: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
