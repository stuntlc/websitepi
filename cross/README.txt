Buildroot cross builds
======================

This folder is /media/q/STORAGE/cross on the Pi 5. It uses the Buildroot
toolchain in /media/q/STORAGE/buildroot-2025.02.17/output/host. The target is
32-bit big-endian ARM (armeb) with musl, not the Pi 5's native architecture.
The current Buildroot configuration uses static linking. Before the first
build, put the SMB share URL (not credentials) in a private .smb-share file:

  printf '%s\n' '//server/share-name' > /media/q/STORAGE/cross/.smb-share
  chmod 600 /media/q/STORAGE/cross/.smb-share

The share must allow guest access, and its experimental directory must exist.
This machine-specific file is intentionally not kept in Git.

Put a C or C++ file, or a project directory containing a Makefile,
CMakeLists.txt or configure script, in this folder. Builds are started explicitly:

  cd /media/q/STORAGE/cross
  ./build.py hello.c
  ./build.py my-project
  ./build.py my-project --system cmake
  ./build.py my-project --system make
  ./build.py my-project --system configure --configure-arg=--disable-doc
  ./build.py my-project --system script

Select --system if multiple build systems exist. Configure receives the target
--host and any --configure-arg values; use --configure-arg=--option syntax.
For special projects, --system script explicitly runs cross-build.sh in the
project copy with the cross-toolchain environment; the script must put the
finished executables in dist/. This mode is never selected automatically.
A single source file is compiled
on its own; use a project for multiple source files. For an individual source
file, CPPFLAGS, CFLAGS, CXXFLAGS, LDFLAGS and LDLIBS can be set in the
environment, for example:

  LDLIBS=-lm ./build.py calculate.c

Each run gets its own directory under output/, with build.log and a bin/
directory containing the resulting big-endian ARM ELF executable(s).
Successful binaries are also copied through guest SMB to a unique folder in
the configured share's experimental/output/. In the chroot this is
/output/<run-name>/; the build prints the exact paths.
SMB transfer errors fail the build and are reported in the log. Errors are
printed to the terminal and saved in the log. If configure creates config.log,
it is retained in the run directory even when configure fails. Old outputs
are not replaced.
Projects build in a temporary copy, not in the original source folder. The
build commands themselves are not sandboxed: only build source you trust.

Make builds receive the cross compiler and tools as make variables and use
Buildroot's target pkg-config and sysroot. Configure projects run configure
then make; CMake builds use Buildroot's generated toolchain file. Projects that hard-code native compilers, need
custom steps, or produce no executable need their own build adjustments.
Libraries must be added to Buildroot and rebuilt in its sysroot; this helper
does not download or install dependencies. Missing headers, libraries and
other compiler errors are shown in build.log. The build does not run binaries.
