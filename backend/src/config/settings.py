from decouple import config
from django.core.exceptions import ImproperlyConfigured

ENV = config("ENVIRONMENT", default="dev").strip().lower()

if ENV == "prod":
    from .prod import *  # noqa: F401,F403
elif ENV == "dev":
    from .dev import *  # noqa: F401,F403
else:
    raise ImproperlyConfigured(
        f"ENVIRONMENT vaut « {ENV} » : valeurs acceptées « dev » ou « prod »."
    )
