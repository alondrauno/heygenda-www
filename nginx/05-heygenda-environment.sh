#!/bin/sh
# Runs before nginx renders its templates: the variant must be named explicitly (dev or prod).
set -eu
case "${HEYGENDA_ENVIRONMENT:-}" in
  dev|prod) echo "heygenda-landing: serving the ${HEYGENDA_ENVIRONMENT} variant" ;;
  *) echo "heygenda-landing: HEYGENDA_ENVIRONMENT must be dev or prod (got '${HEYGENDA_ENVIRONMENT:-}')" >&2; exit 1 ;;
esac
