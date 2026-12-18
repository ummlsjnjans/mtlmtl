from pathlib import Path

from kotobridge.engines.kag import KagAdapter
from kotobridge.engines.malie import MalieAdapter
from kotobridge.engines.renpy import RenPyAdapter
from kotobridge.engines.rpgmaker import RpgMakerAdapter
from kotobridge.engines.tyrano import TyranoAdapter
from kotobridge.engines.vntextpatch import VnTextPatchAdapter, find_vntextpatch_command


def detect_engine(root: Path):
    # Native adapters are preferred where KotoBridge can safely parse and write
    # the project itself. If VNTextPatch is installed, it is preferred for KAG
    # scripts because it has broader engine-specific parsing support.
    # Check executable metadata before extension-based adapters: Malie games
    # often have generic .dat/.bin resources and no distinctive script suffix.
    if MalieAdapter.detect(root):
        return MalieAdapter()

    for adapter_type in (RpgMakerAdapter, RenPyAdapter, TyranoAdapter):
        if adapter_type.detect(root):
            return adapter_type()

    if VnTextPatchAdapter.detect(root) and find_vntextpatch_command():
        return VnTextPatchAdapter()

    if KagAdapter.detect(root):
        return KagAdapter()

    # Return this adapter even if its CLI is missing, so the UI can explain the
    # optional dependency rather than silently saying the engine is unknown.
    if VnTextPatchAdapter.detect(root):
        return VnTextPatchAdapter()
    return None
