#!/bin/sh
set -eu

buildroot=/media/q/STORAGE/buildroot-2025.02.17
version=4.99.5
archive="$buildroot/dl/exim/exim-$version.tar.xz"
template="$buildroot/output/build/exim-$version/Local/Makefile"
patches="$buildroot/package/exim"

test -r "$archive" || { echo "Missing Exim source archive: $archive" >&2; exit 1; }
test -r "$template" || { echo "Missing Buildroot Exim configuration: $template" >&2; exit 1; }

mkdir source dist
tar -xJf "$archive" -C source --strip-components=1
for patch_file in "$patches"/*.patch; do
    test -f "$patch_file" || { echo "No Buildroot Exim patches found" >&2; exit 1; }
    patch -d source -p1 < "$patch_file"
done

sed -i 's/#define GLIBC_IP_OPTIONS/#define DARWIN_IP_OPTIONS/' source/OS/os.h-Linux
cp "$template" source/Local/Makefile
sed -i '/^CC=/d; /^CFLAGS=/d; /^AR=/d; /^RANLIB=/d; /^LD=/d; /^HOSTCC=/d; /^HOSTCFLAGS=/d; /^EXTRALIBS=/d' source/Local/Makefile
{
    printf 'CC=%s\n' "$CC"
    printf 'CFLAGS=%s\n' '-D_LARGEFILE_SOURCE -D_LARGEFILE64_SOURCE -D_FILE_OFFSET_BITS=64 -O2 -g0 -static'
    printf 'AR=%s cq\n' "$AR"
    printf 'RANLIB=%s\n' "$RANLIB"
    printf 'LD=%s\n' "$LD"
    printf 'HOSTCC=%s\n' /usr/bin/gcc
    printf 'HOSTCFLAGS=\nEXTRALIBS=\n'
} >> source/Local/Makefile

export build=br
make -C source makefile
make -C source/build-br macro_predef \
    CC=/usr/bin/gcc LNCC=/usr/bin/gcc CFLAGS=-std=c99 LFLAGS=-fPIC
make -C source 'LFLAGS=-pthread --static' \
    'CFLAGS=-std=c99 -D_LARGEFILE_SOURCE -D_LARGEFILE64_SOURCE -D_FILE_OFFSET_BITS=64 -O2 -g0 -static -DNO_EXECINFO' exim
cp source/build-br/exim dist/exim
