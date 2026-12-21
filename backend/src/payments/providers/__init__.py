from django.utils.module_loading import import_string

from .. import conf
from ..exceptions import UnknownProvider


def get_provider(name):
    """Instancie le provider configuré sous ce nom dans settings.PAYMENTS."""
    config = conf.get("PROVIDERS").get(name)
    if not config or "CLASS" not in config:
        raise UnknownProvider(f"Provider inconnu : {name!r}")
    return import_string(config["CLASS"])(name=name, config=config)
