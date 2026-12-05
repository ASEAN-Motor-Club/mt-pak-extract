#!/bin/bash
# Local helper: build the worktree's UAssetTool with the preinstalled dotnet.
set -euo pipefail
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_NOLOGO=1
export DOTNET_ROLL_FORWARD=Major
export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
export DOTNET_ROOT=/opt/data/dotnet10
export HOME=/opt/data
cd /opt/data/workspace/mt-pak-extract-wt-factorybase
exec /opt/data/dotnet10/dotnet build csharp/UAssetTool/UAssetTool.csproj -c Release --nologo "$@"
