#!/bin/sh
set -e
# Bring the schema up to date and make sure the seed data exists, then start the given command.
alembic upgrade head
python -m app.seed
exec "$@"
