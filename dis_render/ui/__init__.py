"""N-panel assistant: Projekt → Import → Materialien → Kontrolle → Rendern (UI texts in
German)."""

import bpy

from ..core import sidecar
from . import (batch, cut_box, material_check, operators, output_format, panel, 
               setup_box, turntable_box)

_modules = (operators, setup_box, material_check, batch, output_format, cut_box, 
            turntable_box, panel)


def register():
    for module in _modules:
        module.register()
    bpy.app.handlers.save_post.append(sidecar.on_save)      # sidecar follows every save


def unregister():
    if sidecar.on_save in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.remove(sidecar.on_save)
    for module in reversed(_modules):
        module.unregister()