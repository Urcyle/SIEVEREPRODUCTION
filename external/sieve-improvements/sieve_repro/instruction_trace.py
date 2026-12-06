"""Stream and independently validate the instruction study's compressed Zipf inputs."""
from hashlib import sha256
import math
import os
from pathlib import Path
import subprocess

import numpy as np

from .run import file_sha256
from .zipf import RECORD_DTYPE


def generate_compressed_zipf(path, *, objects, requests, alpha, seed,
                             batch_size=1_000_000, gate=None):
    if (type(objects) is not int or type(requests) is not int or type(seed) is not int or
            type(batch_size) is not int or objects <= 0 or requests <= 0 or batch_size <= 0 or
            not 0 <= seed < 2**64 or not math.isfinite(alpha) or alpha < 0):
        raise ValueError('invalid compressed Zipf parameters')
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name+'.part.zst')
    raw_hash = sha256()
    process = None
    try:
        with partial.open('xb') as output:
            if gate:
                gate(partial)
            cdf = np.cumsum(np.power(np.arange(1, objects+1, dtype=np.float64), -alpha))
            cdf /= cdf[-1]
            rng = np.random.Generator(np.random.PCG64(seed))
            process = subprocess.Popen(['zstd', '-q', '-T1', '-3', '-c'], stdin=subprocess.PIPE,
                                       stdout=output, stderr=subprocess.PIPE)
            for start in range(0, requests, batch_size):
                if gate:
                    gate(partial)
                count = min(batch_size, requests-start)
                rows = np.empty(count, dtype=RECORD_DTYPE)
                rows['id'] = np.searchsorted(cdf, rng.random(count), side='left')
                rows['time'] = ((np.arange(start+1, start+count+1, dtype=np.uint64)*604800)//requests).astype(np.uint32)
                rows['size'] = 4000
                rows['next'] = -2
                raw = rows.tobytes()
                raw_hash.update(raw)
                process.stdin.write(raw)
            process.stdin.close()
            status = process.wait(timeout=30)
            error = process.stderr.read().decode(errors='replace')
            if status:
                raise ValueError(f'zstd generation exit {status}: {error[-1000:]}')
            output.flush()
            os.fsync(output.fileno())
        if gate:
            gate(partial)
        scanned = scan_compressed_zipf(partial, objects=objects, requests=requests,
                                      expected_raw_sha256=raw_hash.hexdigest(), gate=gate)
        # Atomic publication that never overwrites a concurrently created input.
        os.link(partial, path)
        partial.unlink()
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return scanned
    finally:
        if process is not None:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if process.stdin and not process.stdin.closed:
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass
            if process.stderr:
                process.stderr.close()


def scan_compressed_zipf(path, *, objects, requests, expected_raw_sha256=None, gate=None):
    if type(objects) is not int or type(requests) is not int or objects <= 0 or requests <= 0:
        raise ValueError('invalid expected trace dimensions')
    path = Path(path)
    raw_hash = sha256()
    seen = np.zeros(objects, dtype=np.bool_)
    process = subprocess.Popen(['zstd', '-q', '-dc', '--', str(path)], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    count = 0
    carry = b''
    try:
        while block := process.stdout.read(24*65536):
            if gate:
                gate(path)
            raw_hash.update(block)
            combined = carry+block
            usable = len(combined)//24*24
            rows = np.frombuffer(combined[:usable], dtype=RECORD_DTYPE)
            if count+len(rows) > requests:
                raise ValueError('compressed trace record count exceeds recipe')
            if np.any(rows['id'] >= objects):
                raise ValueError('compressed trace ID namespace differs from recipe')
            if np.any(rows['size'] != 4000) or np.any(rows['next'] != -2):
                raise ValueError('compressed trace size/next-access schema differs from recipe')
            expected_time = ((np.arange(count+1, count+len(rows)+1, dtype=np.uint64)*604800)//requests).astype(np.uint32)
            if not np.array_equal(rows['time'], expected_time):
                raise ValueError('compressed trace timestamp schema differs from recipe')
            seen[rows['id']] = True
            count += len(rows)
            carry = combined[usable:]
        status = process.wait(timeout=30)
        error = process.stderr.read().decode(errors='replace')
        if status:
            raise ValueError(f'zstd scan exit {status}: {error[-1000:]}')
        if carry or count != requests:
            raise ValueError('compressed trace alignment/record count differs from recipe')
        digest = raw_hash.hexdigest()
        if expected_raw_sha256 is not None and digest != expected_raw_sha256:
            raise ValueError('decompressed trace hash differs from generation')
        return {'record_count':count, 'unique_objects':int(np.count_nonzero(seen)),
                'zero_size_count':0, 'raw_sha256':digest, 'sha256':file_sha256(path),
                'stored_bytes':path.stat().st_size, 'raw_bytes':count*24}
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stderr.close()
