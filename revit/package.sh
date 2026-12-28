#!/usr/bin/env bash
# Revit에 넣을 압축 파일 두 개를 만든다. 사용: revit/package.sh [2026|2027] [출력 폴더]
set -euo pipefail
cd "$(dirname "$0")"
version="${1:-2027}"
mkdir -p "${2:-../out}"
out="$(cd "${2:-../out}" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

cloud="$work/ArchRevit.bundle"
mkdir -p "$cloud"
dotnet publish Cloud -c Release -p:RevitVersion="$version" -p:DebugType=none -o "$cloud/Contents" --nologo -v quiet
sed "s/@VERSION@/$version/g" Cloud/PackageContents.xml > "$cloud/PackageContents.xml"

desktop="$work/desktop"
dotnet publish Desktop -c Release -p:RevitVersion="$version" -p:DebugType=none -o "$desktop/ArchRevit" --nologo -v quiet
mv "$desktop/ArchRevit/ArchRevit.addin" "$desktop/"

python3 - "$work" "$out" "$version" <<'PY'
import shutil, sys
work, out, version = sys.argv[1:]
shutil.make_archive(f"{out}/ArchRevit-cloud-{version}", "zip", work, "ArchRevit.bundle")
shutil.make_archive(f"{out}/ArchRevit-desktop-{version}", "zip", f"{work}/desktop")
PY
ls -l "$out"/ArchRevit-*-"$version".zip
