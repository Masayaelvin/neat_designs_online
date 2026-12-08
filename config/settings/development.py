from .base import *

DEBUG = True
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "phylacteried-takisha-nonilluminatingly.ngrok-free.dev"
]

CSRF_TRUSTED_ORIGINS = [
    "https://phylacteried-takisha-nonilluminatingly.ngrok-free.dev",
]
