"""
conftest.py
===========
Adds the project root to sys.path so pytest can find the `src` module
regardless of where pytest is invoked from.

Place this file in the project root (same level as main.py and src/).
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))
