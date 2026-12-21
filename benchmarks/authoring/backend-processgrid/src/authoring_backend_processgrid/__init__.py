"""A backend of the authoring benchmark's checker: the Python engine `processgrid`.

The checker starts `authoring-backend-processgrid` in this project's environment and talks to it
by JSON lines on its standard input and output; the protocol is in `server`. The engine is a
black box behind `processgrid.checking`: this package only carries requests to it and its answers
back.
"""

from __future__ import annotations

__version__ = "0.1.0"
