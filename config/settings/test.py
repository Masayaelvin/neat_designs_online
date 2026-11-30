import os

from .development import *

DATABASES = {
    **DATABASES,
    "default": {
        **DATABASES["default"],
        "USER": os.getenv("TEST_DB_USER"),
        "PASSWORD": os.getenv("TEST_DB_PASSWORD"),
        "TEST": {
            "NAME": os.getenv(
                "TEST_DB_NAME",
                "test_neat_designs_db",
            ),
        },
    },
}