"""Keep package imports working when the benchmark files live at repo root."""

from pathlib import Path

__package__ = __name__
__path__ = [str(Path(__file__).resolve().parent)]
if __spec__ is not None:
    __spec__.submodule_search_locations = __path__
