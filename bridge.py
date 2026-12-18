import json
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
U32 = struct.Struct(">I")


class Helper:
    def __init__(self):
        self.proc = subprocess.Popen([ROOT / ".build/helper"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE)

    def read(self, size):
        data = self.proc.stdout.read(size)
        if len(data) != size:
            raise EOFError("helper_pipe_closed")
        return data

    def call(self, cmd, **fields):
        payload = b"\x01" + json.dumps(dict(cmd=cmd, **fields)).encode()
        if len(payload) > 1048576:
            raise ValueError("request_too_large")
        self.proc.stdin.write(U32.pack(len(payload)) + payload)
        self.proc.stdin.flush()
        size, = U32.unpack(self.read(4))
        if not 1 <= size <= 64 * 1024**2:
            raise ValueError("bad_frame_size")
        data = self.read(size)
        if data[0] == 1:
            return json.loads(data[1:])
        if data[0] == 2:
            n, = U32.unpack(data[1:5])
            return json.loads(data[5:5+n]), data[5+n:]
        raise ValueError("unknown_payload")

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)
        self.proc.stdout.close()
