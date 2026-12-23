#!/usr/bin/env bash
# One-time WSL 2 setup: uv and Python 3.13 if missing, a Linux environment on
# the Linux filesystem, and a check that CUDA and the Nunchaku packages are
# there. Safe to re-run. From the repo root, inside WSL:
#
#     bash wsl/setup.sh
set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=wsl/env.sh
source wsl/env.sh

# The same pinned installer as install.ps1 and linux/setup.sh.
UV_VERSION=0.12.7

if ! grep -qi microsoft /proc/version 2>/dev/null; then
    echo "warning: not a WSL kernel; this assumes the Windows NVIDIA driver is mapped in" >&2
fi
if ! command -v nvidia-smi >/dev/null 2>&1 || ! smi_header=$(nvidia-smi 2>&1); then
    echo "nvidia-smi does not work here. Update the Windows NVIDIA driver; do not install" >&2
    echo "a Linux driver inside WSL (docs.nvidia.com/cuda/wsl-user-guide)." >&2
    exit 1
fi
if [[ "$smi_header" =~ CUDA\ (UMD\ )?Version:\ *([0-9]+)\.([0-9]+) ]]; then
    cuda_major=${BASH_REMATCH[2]}
    cuda_minor=${BASH_REMATCH[3]}
    if [ "$cuda_major" -lt 13 ]; then
        echo "The Windows driver supports CUDA $cuda_major.$cuda_minor; AuraDream's PyTorch needs CUDA 13.0 or higher." >&2
        echo 'Update the Windows NVIDIA driver and reboot. Do not install a Linux driver or the CUDA Toolkit inside WSL.' >&2
        exit 1
    fi
    echo "Windows NVIDIA driver: CUDA $cuda_major.$cuda_minor (13.0 or higher is needed)."
else
    echo 'warning: the driver CUDA version could not be read; the PyTorch CUDA check below must pass.' >&2
fi

if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
    echo "note: no C compiler here. env.sh sets TORCH_DISABLE_NATIVE_JIT=1 so torch does not" >&2
    echo "      need one; 'sudo apt install gcc' lifts that if you ever want its Triton kernels." >&2
fi

installed_uv=0
if ! command -v uv >/dev/null 2>&1; then
    if ! command -v curl >/dev/null 2>&1; then
        echo "uv is not installed, and curl, which its installer is fetched with, is not either." >&2
        echo "Install curl (sudo apt install curl), then run bash wsl/setup.sh again." >&2
        exit 1
    fi
    curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | sh
    # For the rest of *this* script only: the export dies with it, and the
    # installer's rc-file edit reaches only future shells - so the shell that
    # ran setup.sh has to be told below, or the very next command it is
    # given, serve.sh, ends in "uv: command not found".
    export PATH="$HOME/.local/bin:$PATH"
    if ! command -v uv >/dev/null 2>&1; then
        echo "uv's installer ran, but uv was not found afterwards." >&2
        echo "Read its output above, then run bash wsl/setup.sh again." >&2
        exit 1
    fi
    installed_uv=1
fi

mkdir -p "$AURADREAM_OUTPUTS_DIR" "$(dirname "$AURADREAM_DB_PATH")"
uv python install 3.13
uv sync                        # Linux cu130 torch, plus kernels and bitsandbytes

uv run python - <<'PY'
import sys
from importlib.metadata import version

import torch

ok = torch.cuda.is_available()
print(f"python {sys.version.split()[0]}  torch {torch.__version__}  cuda {'ok' if ok else 'MISSING'}")
if not ok:
    print("PyTorch cannot use CUDA. Update the Windows NVIDIA driver, reboot and run bash wsl/setup.sh again.", file=sys.stderr)
    raise SystemExit(1)
cap = torch.cuda.get_device_capability()
fp4 = "nvfp4 ok" if cap >= (10, 0) else "pre-Blackwell: use the int4 repos"
print(f"{torch.cuda.get_device_name(0)}  sm_{cap[0]}{cap[1]}  {fp4}")
if cap < (10, 0):
    print("Before sourcing wsl/env.sh in each new shell, run (or put this before its source line in ~/.bashrc):")
    print("    export AURADREAM_NUNCHAKU_FORMAT=int4")
print(f"kernels {version('kernels')}  bitsandbytes {version('bitsandbytes')}")
PY

uv run python -m backend.doctor

# The prompt critic's pinned llama.cpp build (backend/critic/__init__.py) takes
# glibc 2.38 or newer and three libraries from the system rather than its own
# tree; a fresh WSL Ubuntu has no libgomp1. The app checks the same before the
# critic's first 5 GB download, and refuses there without them.
# shellcheck source=../linux/critic_libs.sh
. "$REPO/linux/critic_libs.sh"
check_critic_libs

if [ "$installed_uv" = 1 ]; then
    cat <<MSG

uv was just installed. This shell cannot see it yet; run this first:

    . "\$HOME/.local/bin/env"
MSG
fi

# An absolute path: .bashrc runs at shell start, where a WSL shell begins in
# \$HOME and a relative `source wsl/env.sh` fails - leaving UV_PROJECT_ENVIRONMENT
# unset, so the next `uv run` from the checkout finds the Windows .venv, judges
# it broken and replaces it.
cat <<MSG

Ready. Every new WSL shell needs the environment first:

    source $PWD/wsl/env.sh     # or put that line in ~/.bashrc
    bash wsl/serve.sh          # then open http://127.0.0.1:7860 in a Windows browser

The gated official repos (krea/Krea-2-Turbo, FLUX.1-Krea-dev) also need
'uv run hf auth login' in here; the lite-infer re-uploads do not.
MSG
