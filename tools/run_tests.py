"""Run focused pytest or a packaged headless check with bounded owned scratch."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from project_runs import Run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", metavar="REASON", default="", help="pin this run for follow-up work")
    parser.add_argument("--headless", type=Path, help="packaged executable to check")
    parser.add_argument("--mode", default="immediate")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    extra = args.args[1:] if args.args[:1] == ["--"] else args.args
    # Never let pytest erase an arbitrary supplied basetemp or write reports elsewhere.
    if any(value.startswith(("--basetemp", "--junit", "--override-ini", "--rootdir")) or value == "-o" for value in extra):
        parser.error("The managed runner owns temp/report paths; pass test selections and normal pytest flags only")
    project = Path(__file__).resolve().parent.parent
    scenario = "headless-" + args.mode if args.headless else "pytest"
    run = Run(project, scenario, keep=args.keep)
    if args.headless:
        command = [str(args.headless.resolve(strict=True)), "--headless-check", str(run.payload / "headless"), "--check-mode", args.mode]
    else:
        command = [sys.executable, "-m", "pytest", "--basetemp", str(run.payload / "pytest"),
                   "--junitxml", str(run.path / "junit.xml"), *extra]
    code = 1
    try:
        code = run.execute(command)
        if args.headless:
            reports = list((run.payload / "headless").glob("run-*/result.json"))
            results = [json.loads(report.read_text(encoding="utf-8")) for report in reports]
            # Preserve results outside the payload before removing a successful fixture.
            from project_runs import write_json
            write_json(run.path / "headless-results.json", results)
            if not results or any(result.get("status") != "passed" for result in results):
                code = code or 1
    except BaseException:
        code = 1
        import traceback
        (run.path / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    finally:
        if not run.record["children"]:
            run.finish(code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
