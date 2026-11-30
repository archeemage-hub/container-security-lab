"""Bounded, non-destructive operations inside a disposable diagnostic container."""
import ctypes
import json
import os
import socket
import sys
from pathlib import Path


def attempt(operation):
    try:
        details = operation()
        return {"allowed": True, "details": details}
    except OSError as error:
        return {"allowed": False, "errno": error.errno, "error": error.strerror}


def write_system_file():
    path = Path("/etc/csl-differential-probe")
    path.write_text("disposable container only\n")
    path.unlink()
    return "created and removed"


def raw_socket():
    with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP):
        return "opened and closed; no packets sent"


def process_group():
    if os.uname().machine != "x86_64":
        raise RuntimeError("The syscall-number probe is defined only for Linux x86_64.")
    library = ctypes.CDLL(None, use_errno=True)
    result = library.syscall(121, 0)  # getpgid(0) on Linux x86_64
    if result == -1:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return result


if __name__ == "__main__":
    operation = {"rootfs": write_system_file, "raw_socket": raw_socket,
                 "getpgid": process_group}[sys.argv[1]]
    print(json.dumps({"uid": os.getuid(), "gid": os.getgid(),
                      "operation": sys.argv[1], **attempt(operation)}))
