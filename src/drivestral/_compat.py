"""Compatibility shims that must run before third-party imports.

Windows ARM64 (Snapdragon) laptops usually run an emulated x64 Python. Polars
then reads the ARM CPU flag table but its wheel advertises x86 flags (`sse3`),
so the startup check aborts with `RuntimeError: unknown feature flag: 'sse3'`.
The check is meaningless under emulation, and Polars documents
`POLARS_SKIP_CPU_CHECK` as the escape hatch. Importing `drivestral` applies the
flag before Polars is imported; it is a no-op on every other platform.
"""

from __future__ import annotations

import os
import platform


def apply() -> None:
    if os.name == "nt" and platform.machine().lower() in {"arm64", "aarch64"}:
        os.environ.setdefault("POLARS_SKIP_CPU_CHECK", "1")

    # Hugging Face's new "Xet" transfer backend fails on this network
    # (CAS reconstruction error) and, worse, retries silently for minutes.
    # The classic CDN path downloads the 2 MB parquet in ~2s, so opt out.
    # huggingface_hub reads this at import time, hence the placement here.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


apply()
