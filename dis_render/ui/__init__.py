"""N-panel assistant: Projekt → Import → Materialien → Kontrolle → Rendern (UI texts in
German)."""
from . import material_check, operators, panel

_modules = (operators, material_check, panel)


def register():
    for module in _modules:
        module.register()


def unregister():
    for module in reversed(_modules):
        module.unregister()