"""DIS Render Tool – Blender extension for D.I.S GermanyGmbH  product renderings.

Layers (docs/DESIGN.md D2):
    core/  pure bpy logic without UI (testable, usable headless and in batch jobs)
    ui/    step-by-step assistant in the N-panel
"""
from . import ui


def register():
    ui.register()


def unregister():
    ui.unregister()
