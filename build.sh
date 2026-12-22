#!/usr/bin/env bash
# Build script run by Render on every deploy (see render.yaml).
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --no-input
python manage.py migrate --no-input

# Demo data: loaded once on an empty database; the demo pictures are put back on every
# deploy, because the free plan's disk is wiped. Set KHADAMNI_RESEED=1 and redeploy to
# start again from fresh demo data (dates are relative to the day of the deploy).
if [ "${KHADAMNI_RESEED:-0}" = "1" ]; then
  python manage.py seed_demo --reset
else
  python manage.py seed_demo
fi
