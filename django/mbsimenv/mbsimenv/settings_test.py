import os
import tempfile

# Tests must never read from or write to the production/local database or media tree.
os.environ.setdefault("MBSIMENVSEC_DJANGOSECRETKEY", "mbsimenv-test-secret-key")
os.environ.setdefault("MBSIMENVSERVERNAME", "testserver")
os.environ.setdefault("MBSIMENVTAGNAME", "latest")

from .settings_base import *  # noqa: E402,F401,F403

DEBUG = False
MBSIMENV_TYPE = "local"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

DATABASES = {
  "default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": ":memory:",
  }
}

MEDIA_ROOT = tempfile.mkdtemp(prefix="mbsimenv-test-media-")
DEFAULT_FILE_STORAGE = "django.core.files.storage.FileSystemStorage"
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

CSRF_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
# The application serializer imports the optional PyGithub package for every session.
# Tests use Django's built-in JSON serializer so they do not depend on PyGithub.
SESSION_SERIALIZER = "django.contrib.sessions.serializers.JSONSerializer"
PASSWORD_HASHERS = [
  "django.contrib.auth.hashers.MD5PasswordHasher",
]
