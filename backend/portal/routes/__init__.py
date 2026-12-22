"""Every API router, mounted under /v1 by portal.create_app()."""

from importlib import import_module

_PACKAGES = ['authentication', 'onboarding', 'security', 'cards', 'payments', 'scan', 'bills', 'card_transfers', 'activity', 'help', 'tracked', 'money', 'autopay']

ROUTERS = [import_module(f'{__name__}.{name}').router for name in _PACKAGES]
ROUTERS += import_module(f'{__name__}.staff').routers        # Admin / Support portals
