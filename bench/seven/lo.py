# Brings the loopback up in a private network namespace, then runs the command.
import fcntl, os, socket, struct, sys
s = socket.socket(); r = struct.pack("16sH14s", b"lo", 1 | 64, b""); fcntl.ioctl(s, 0x8914, r); os.execvp(sys.argv[1], sys.argv[1:])
