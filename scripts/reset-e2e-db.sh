#!/bin/sh
set -eu

case "${DATABASE_URL:-}" in
  */rubricflow_e2e) ;;
  *) echo "Refusing to reset a database not named rubricflow_e2e" >&2; exit 1 ;;
esac

(cd apps/api && alembic downgrade base)
(cd apps/api && alembic upgrade head)
python -m rubricflow_api.bootstrap_admin
