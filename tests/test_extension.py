import unittest

import bpy

import dis_render


class TestRegistration(unittest.TestCase):
    def test_register_unregister(self):
        dis_render.register()
        try:
            self.assertTrue(hasattr(bpy.types, "DISRENDER_PT_main"))
        finally:
            dis_render.unregister()
        self.assertFalse(hasattr(bpy.types, "DISRENDER_PT_main"))
