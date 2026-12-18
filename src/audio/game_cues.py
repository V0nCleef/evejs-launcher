"""Final, immutable 48 kHz mono PCM mixes for the private builds."""
from functools import lru_cache
from pathlib import Path
import hashlib

SAMPLE_RATE = 48000
MIXES = {
    "arrival": (442644, "5b3aeca50d72f4d7fe1da52485bb210e46ea045dc2dbea66419a98fe626cd028"),
    "departure": (336000, "407f0aaadbb43f6e5b1b6eb59f09b3402f82642fa11a8923633348f2a120e2fc"),
}

@lru_cache(maxsize=1)
def packaged_cues():
    root = Path(__file__).resolve().parents[2] / "art" / "console"
    clips = {}
    for name, (size, sha) in MIXES.items():
        path = root / (name + ".pcm")
        try:
            with path.open("rb") as stream:
                data = stream.read(size + 1)
        except OSError:
            continue
        if len(data) == size and hashlib.sha256(data).hexdigest() == sha:
            clips[name] = data
    return clips
