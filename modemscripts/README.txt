Puma 5 NFS backup

These are copies of the working files from the modem USB share. The kernel
modules were built for this modem's 2.6.39.3 ARMv6 kernel and are not
generally compatible with other kernels. nfsscript expects all six files in
/tmp/usb, including an executable mount.nfs.puma5-netconfig and nfsscript.
It mounts 10.0.0.77:/ssd1 at /tmp/nfstest; review those paths before use.

The mount helper uses netconfig in /tmp/usb. Keep it with the modules and
script. Restoring the files does not automatically start or mount anything.
