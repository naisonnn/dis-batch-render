"""N-panel assistant: Projekt → Import → Materialien → Kontrolle → Rendern (UI texts German)."""
from . import panel

_modules = (panel,)


def register():
    for module in _modules:
        module.register()


def unregister():
    for module in reversed(_modules):
        module.unregister()
