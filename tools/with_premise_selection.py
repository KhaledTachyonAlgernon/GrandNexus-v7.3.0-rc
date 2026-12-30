#!/usr/bin/env python
"""
Logbook 352: run a script with the repaired premise selection as the default of every LivingMemory, in this process only
(child processes keep the repository's default). A script that sets the option itself keeps its own choice.

  python -B -W ignore tools/with_premise_selection.py per_write|grouped SCRIPT [ARGS...]
"""
import pathlib
import runpy
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from grandnexus.cognition.living import LivingMemory          # noqa: E402

if __name__ == "__main__":
    mode = sys.argv[1]
    if mode not in ("per_write", "grouped"):
        sys.exit(__doc__)
    init = LivingMemory.__init__

    def on(self, *a, **k):
        init(self, *a, **k)
        self.premise_selection, self.premise_rebuild = True, mode

    LivingMemory.__init__ = on
    sys.argv = sys.argv[2:]
    sys.path[0] = str(pathlib.Path(sys.argv[0]).resolve().parent)
    sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))
    runpy.run_path(sys.argv[0], run_name="__main__")
