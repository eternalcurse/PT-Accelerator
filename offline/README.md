# Optional offline build inputs

Online builds do not need any extra files here. This directory is not part of the running image.

For disconnected builds, supply CPython 3.13 manylinux wheels for all packages pinned in
`requirements.txt` under `amd64/` or `arm64/`, plus the matching
`cfst_linux_amd64.tar.gz` or `cfst_linux_arm64.tar.gz` here. BuildKit selects the
target architecture. See [CFST checksums](../tools/install.py).
