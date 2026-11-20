SECRET_KEY = "dev-only"
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = ["careplan"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]  # no CSRF: keep it minimal
ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }
]

# SQLite file lives on a Docker volume (/data) so it survives restarts
DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "/data/db.sqlite3"}
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
