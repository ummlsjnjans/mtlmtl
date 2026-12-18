from __future__ import annotations

from kotobridge.engines.malie_camellia import MalieCamelliaProfile, decrypt_block as decrypt_camellia, encrypt_block as encrypt_camellia
from kotobridge.engines.malie_cfi import MalieCfiProfile, decrypt_block as decrypt_cfi, encrypt_block as encrypt_cfi


MalieProfile = MalieCamelliaProfile | MalieCfiProfile


def decrypt_malie_block(block: bytes | bytearray, offset: int, profile: MalieProfile) -> bytes:
    if isinstance(profile, MalieCamelliaProfile):
        return decrypt_camellia(block, offset, profile)
    if isinstance(profile, MalieCfiProfile):
        return decrypt_cfi(block, offset, profile)
    raise TypeError(f"Unsupported Malie cipher profile type: {type(profile).__name__}")


def encrypt_malie_block(block: bytes | bytearray, offset: int, profile: MalieProfile) -> bytes:
    if isinstance(profile, MalieCamelliaProfile):
        return encrypt_camellia(block, offset, profile)
    if isinstance(profile, MalieCfiProfile):
        return encrypt_cfi(block, offset, profile)
    raise TypeError(f"Unsupported Malie cipher profile type: {type(profile).__name__}")
