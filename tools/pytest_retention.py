"""Default pytest scratch lifecycle, also used without the explicit test wrapper."""
from pathlib import Path

import pytest

from .project_runs import Run


def pytest_configure(config):
    # Respect external runners/xdist and a caller's explicit basetemp. They own
    # their fixtures; never adopt or delete those directories implicitly.
    if config.option.basetemp is not None or hasattr(config, "workerinput"):
        return
    project = Path(__file__).resolve().parent.parent
    run = Run(project, "pytest")
    config._owned_scratch_run = run
    config._owned_scratch_status = 2
    # Registered before fixture/config cleanups, so LIFO cleanup closes their
    # handles before attempting Windows removal.
    config.add_cleanup(lambda: run.finish(config._owned_scratch_status))
    config.option.basetemp = str(run.payload / "pytest")
    if not getattr(config.option, "xmlpath", None):
        config.option.xmlpath = str(run.path / "junit.xml")


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    run = getattr(session.config, "_owned_scratch_run", None)
    if run:
        session.config._owned_scratch_status = int(exitstatus)
