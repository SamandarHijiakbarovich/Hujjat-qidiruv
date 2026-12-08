#!/bin/sh
set -e

# Tesseract til fayllari joylashgan papka (Debian versiyasiga qarab farq qiladi)
[ -f /etc/tessdata.env ] && . /etc/tessdata.env

python manage.py migrate --noinput

# 1 ta worker: model va xotiradagi indeks bitta jarayonda saqlanadi.
# Bir vaqtdagi so'rovlarni threadlar bajaradi.
exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 1 \
    --threads "${GUNICORN_THREADS:-8}" \
    --timeout 300 \
    --access-logfile -
