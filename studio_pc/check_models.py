"""Is every .safetensors model file COMPLETE? (a stopped download leaves a file that looks big enough but ends
early). Reads each file's own header: the last tensor must end exactly at the end of the file.
    python check_models.py <folder> [<folder> ...]   -> prints 'OK <file>' or 'BAD <file> <have> <need>'; exit 1 if any BAD"""
import json
import os
import struct
import sys


def complete(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n <= 0 or n > 100_000_000:
            return False, size, -1
        head = json.loads(f.read(n).decode("utf-8"))
    end = max((v["data_offsets"][1] for k, v in head.items() if k != "__metadata__"), default=0)
    need = 8 + n + end
    return size == need, size, need


if __name__ == "__main__":
    bad = 0
    for d in sys.argv[1:]:
        for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if fn.endswith(".safetensors"):
                p = os.path.join(d, fn)
                try:
                    ok, have, need = complete(p)
                except Exception as e:
                    ok, have, need = False, os.path.getsize(p), str(e)[:60]
                print(("OK " if ok else "BAD ") + fn + ("" if ok else f" {have} {need}"))
                bad += 0 if ok else 1
    sys.exit(1 if bad else 0)
