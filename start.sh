#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ -x "${ROOT}/bin/python" ]]; then
  PYTHON="${ROOT}/bin/python"
elif [[ -f "${ROOT}/bin/activate" ]]; then
  # shellcheck source=/dev/null
  source "${ROOT}/bin/activate"
  PYTHON="python"
else
  PYTHON="python3"
fi

"${PYTHON}" "${ROOT}/make_lesson_mp3.py" "$@"

# OS-dependent sync configuration kept directly in this script.
OS_NAME="$(uname -s)"
LOCAL_OUTPUT_DIR="output"
SYNC_OUTPUT_SUBPATH="elouise/vokabeln"

case "${OS_NAME}" in
  Darwin)
    SYNC_PARENT_DIR="/Users/svanteschubert/Library/CloudStorage/GoogleDrive-svante.schubert@gmail.com/Other computers/Mein Laptop/Google Drive/berlin-tausch"
    ;;
  *)
    SYNC_PARENT_DIR=""
    ;;
esac

if [[ -z "${SYNC_PARENT_DIR}" ]]; then
  echo "No sync target configured for OS: ${OS_NAME}" >&2
  exit 1
fi

SOURCE_DIR="${ROOT}/${LOCAL_OUTPUT_DIR}"
DEST_DIR="${SYNC_PARENT_DIR}/${SYNC_OUTPUT_SUBPATH}"
LOCAL_ZIP_PATH="${ROOT}/Vokabel.zip"
DRIVE_ZIP_PATH="${DEST_DIR}/Vokabel.zip"

if [[ ! -d "${SOURCE_DIR}" ]]; then
  echo "Local output directory not found: ${SOURCE_DIR}" >&2
  exit 1
fi

mkdir -p "${DEST_DIR}"

if ! command -v zip >/dev/null 2>&1; then
  echo "zip command not found. Please install zip." >&2
  exit 1
fi

rm -f "${LOCAL_ZIP_PATH}"
TMP_ZIP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_ZIP_DIR}"' EXIT
mkdir -p "${TMP_ZIP_DIR}/vokabel"
cp -R "${SOURCE_DIR}/". "${TMP_ZIP_DIR}/vokabel/"
(
  cd "${TMP_ZIP_DIR}"
  zip -rq "${LOCAL_ZIP_PATH}" "vokabel"
)
cp -f "${LOCAL_ZIP_PATH}" "${DRIVE_ZIP_PATH}"
echo "Created local ZIP: ${LOCAL_ZIP_PATH}"
echo "Copied ZIP to Google Drive: ${DRIVE_ZIP_PATH}"
