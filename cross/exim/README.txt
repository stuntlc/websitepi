This project rebuilds Exim 4.99.5 using the existing Buildroot source archive,
patches, configured Local/Makefile, and armeb musl toolchain. It builds in a
temporary project copy and does not change the Buildroot tree.

Run from /media/q/STORAGE/cross:

  ./build.py exim --system script

The binary is built only; it is not installed, given setuid permissions, or
started. Exim needs its own users, configuration, directories and safe relay
policy before it can operate as a mail server.
