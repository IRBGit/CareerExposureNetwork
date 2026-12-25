"""Template for the WSGI configuration file on PythonAnywhere.

Open the WSGI configuration file from the Web tab, replace everything in it
with this file, and change YOUR-USERNAME to your PythonAnywhere username.
See docs/DEPLOY_PYTHONANYWHERE.md.
"""

import sys

project_home = "/home/YOUR-USERNAME/CareerExposureNetwork"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

from wsgi import application  # noqa: E402, F401
