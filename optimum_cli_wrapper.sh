#!/bin/bash
# Wrapper che garantisce l'uso dell'openvino_env corretto
export PYTHONPATH=""
export PYTHONNOUSERSITE=1
exec /home/samu/progetti/openvino_env/bin/python3 \
    /home/samu/.local/lib/python3.12/site-packages/optimum/commands/optimum_cli.py \
    "$@"
