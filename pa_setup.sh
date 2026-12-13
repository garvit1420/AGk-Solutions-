#!/bin/bash
# Run in a PythonAnywhere Bash console AFTER uploading dist.zip to your home folder (~).
# Usage: bash pa_setup.sh
set -e
U=$(whoami)
cd ~
[ -d AGk-Solutions- ] || git clone https://github.com/garvit1420/AGk-Solutions-.git
cd AGk-Solutions-
git pull

# React build
rm -rf frontend/dist
unzip -q -o ~/dist.zip -d frontend/ || true  # Windows zip warns about backslashes; it still extracts
[ -f frontend/dist/index.html ] || { echo "dist/index.html missing"; exit 1; }

# Python env
source virtualenvwrapper.sh
mkvirtualenv agk --python=python3.12 2>/dev/null || workon agk
cd backend
pip install -r requirements.txt

# .env (generated once)
if [ ! -f .env ]; then
  KEY=$(python -c "from django.core.management.utils import get_random_secret_key as k; print(k())")
  cat > .env <<EOF
SECRET_KEY=$KEY
DEBUG=False
ALLOWED_HOSTS=$U.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://$U.pythonanywhere.com
DATABASE_URL=sqlite:///db.sqlite3
EOF
fi

export DJANGO_SETTINGS_MODULE=config.settings.prod
python manage.py migrate
python manage.py collectstatic --noinput
mkdir -p media

echo
echo "DONE. Now on the Web tab: Manual config, Python 3.12,"
echo "  Source code : /home/$U/AGk-Solutions-/backend"
echo "  Virtualenv  : /home/$U/.virtualenvs/agk"
echo "  Static files: /media/  ->  /home/$U/AGk-Solutions-/backend/media"
echo "  WSGI file   : see the 4 lines in the instructions"
echo "Then create an admin:  python manage.py createsuperuser"
