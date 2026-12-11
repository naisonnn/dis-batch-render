"""N-panel assistant: Projekt → Import → Materialien → Kontrolle → Rendern (UI texts in
German)."""
from . import batch, material_check, operators, panel

_modules = (operators, material_check, batch, panel)


def register():
    for module in _modules:
        module.register()


def unregister():
    for module in reversed(_modules):
        module.unregister()