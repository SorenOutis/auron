#!/bin/sh
# Container entrypoint: migrate, then serve.
#
# `set -e` matters more than it looks. Without it a failed migration is a log line, and the
# API comes up against a schema it does not match — which fails later, in the middle of a
# run, instead of here where the deployer is still watching.
set -eu

echo "auron: applying migrations"
alembic upgrade head

echo "auron: starting $*"
exec "$@"
