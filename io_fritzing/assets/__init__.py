import sys
import os
sys.path.append(os.path.abspath(os.path.dirname(__file__)))

from .resistors import register as resistor_register, unregister as resistor_unregister
from .perfboard import register as perfboard_register, unregister as perfboard_unregister

def register():
    resistor_register()
    perfboard_register()

def unregister():
    perfboard_unregister()
    resistor_unregister()
