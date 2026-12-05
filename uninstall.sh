#!/bin/sh
set -eu
systemctl disable --now fnos-login-theme-gateway.service fnos-login-studio.service 2>/dev/null || true
printf '已停用登录页外观工具和独立入口；原飞牛入口不受影响，素材及设置仍保留。\n'
