# uharfbuzz is a Cython extension that ships no type stubs, so the type checker cannot
# see the names it re-exports. Treat every attribute as Any.
from typing import Any

def __getattr__(name: str) -> Any: ...
