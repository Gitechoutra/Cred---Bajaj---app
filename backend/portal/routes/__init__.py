"""Every API router, mounted under /v1 by portal.create_app()."""

from importlib import import_module

_PACKAGES = ['authentication', 'onboarding', 'loans', 'security', 'cards', 'payments', 'scan', 'tracked', 'bills', 'card_transfers', 'activity', 'help']

ROUTERS = [import_module(f'{__name__}.{name}').router for name in _PACKAGES]
ROUTERS += import_module(f'{__name__}.staff').routers        # Admin / Support portals
