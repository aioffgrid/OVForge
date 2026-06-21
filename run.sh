#!/bin/bash
# OVForge launcher — usa openvino_env con PyQt6 su Wayland
cd "$(dirname "$0")"
exec env \
  QT_QPA_PLATFORM=wayland \
  WAYLAND_DISPLAY=/run/user/1000/wayland-0 \
  /home/samu/progetti/openvino_env/bin/python3 main.py "$@"
