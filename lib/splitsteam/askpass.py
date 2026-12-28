#!/usr/bin/python3 -I
"""sudo runs this, as the user, when an update from the join screen needs a password.

It asks the join screen through a socket that only the user can open. sudo reads the
answer from our output, which is a pipe. No answer means that the user cancelled.
"""
import ctypes
import os
import socket
import sys

PR_SET_DUMPABLE = 4  # from linux/prctl.h
if sys.stdout.isatty() or ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0):
    sys.exit("this is only for sudo")  # never in a terminal, or in a crash dump
with socket.socket(socket.AF_UNIX) as sock:
    sock.connect(os.environ["SPLITSTEAM_ASKPASS"])
    with sock.makefile("rb") as answer:
        sys.stdout.buffer.write(answer.read())
