"""Command line entry point: ``bwa <command>``. dbt itself is run through the Makefile."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from bwa.config import ROOT, db_path

EXIT_REJECTED = 3


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def cmd_sample(args) -> int:
    from bwa import sample

    out = Path(args.out)
    if args.broken:
        print(sample.write_broken(out))
        return 0
    injected = sample.generate(out, seed=args.seed)
    print(f"wrote {injected['raw_rows']:,} trip rows ({injected['valid_trips']:,} valid) to {out}")
    return 0


def cmd_download(args) -> int:
    from bwa import download

    out = Path(args.out)
    if not args.skip_trips:
        download.download_trips(args.start, args.end, out)
    if not args.skip_gbfs:
        download.download_station_information(out)
    if not args.skip_weather:
        # A monthly file also holds trips that started a day or two before the month (they
        # ended inside it), so weather starts a few days early.
        first = date.fromisoformat(f"{args.start}-01") - timedelta(days=3)
        ey, em = (int(x) for x in args.end.split("-"))
        last = date(ey + (em == 12), em % 12 + 1, 1)  # first day of the month after `end`
        download.download_weather(first, last, out)
    return 0


def cmd_load(args) -> int:
    from bwa import load

    results = load.load_dir(Path(args.data_dir), Path(args.db) if args.db else None)
    width = max((len(r.file_name) for r in results), default=10)
    for r in results:
        extra = f"  {r.message}" if r.message else ""
        print(f"{r.kind:8} {r.file_name:{width}}  {r.status:9} rows={r.rows_loaded:>10,}{extra}")
    rejected = [r for r in results if r.status == "rejected"]
    if rejected:
        print(f"{len(rejected)} file(s) rejected; nothing from them was loaded.", file=sys.stderr)
        return EXIT_REJECTED
    return 0


def cmd_status(args) -> int:
    import duckdb

    con = duckdb.connect(str(Path(args.db) if args.db else db_path()), read_only=True)
    df = con.execute(
        """select loaded_at, kind, file_name, status, rows_loaded, message
           from raw.load_manifest order by loaded_at"""
    ).df()
    print(df.to_string(index=False))
    return 0


def cmd_results(args) -> int:
    from bwa import results

    results.run(Path(args.db) if args.db else db_path(), Path(args.out))
    print(f"wrote {Path(args.out) / 'RESULTS.md'}")
    return 0


def _assistant_setup(args, with_docs: bool = True):
    from bwa.assistant import agent, guard, schema
    from bwa.assistant.llm import client_from_env

    client = client_from_env()
    if hasattr(client, "check"):
        client.check()  # raises ModelUnavailable with the fix
    print(f"model {client.name}; reading the schema...", file=sys.stderr, flush=True)
    con = guard.open_readonly(Path(args.db) if args.db else db_path())
    # A model-written join can explode. Cap DuckDB so it fails fast instead of pushing a
    # laptop that is also running the model into swap.
    con.execute(f"SET memory_limit = '{os.getenv('BWA_QUERY_MEMORY', '2GB')}'")
    con.execute("SET threads = 4")
    context = schema.build_context(con, with_docs=with_docs)
    return con, context, agent.load_fewshot(), client


def _progress(i: int, n: int, rec: dict) -> None:
    status = "ok  " if rec["match"] else ("miss" if rec["executed"] else "fail")
    print(
        f"[{i:>2}/{n}] {rec['id']:<4} {status} {rec['latency_s']:>5.1f}s",
        file=sys.stderr,
        flush=True,
    )


def _model_error(exc: Exception) -> int:
    print(f"error: {exc}", file=sys.stderr)
    return 2


def cmd_ask(args) -> int:
    from bwa.assistant import agent
    from bwa.assistant.llm import ModelUnavailable

    try:
        con, context, fewshot, client = _assistant_setup(args)
    except ModelUnavailable as exc:
        return _model_error(exc)
    ans = agent.ask(args.question, client=client, con=con, context=context, fewshot=fewshot)
    print(ans.sql or "")
    if ans.ok:
        print(ans.result.to_string(index=False, max_rows=50))
        return 0
    print(f"error after {ans.attempts} attempt(s): {ans.error}", file=sys.stderr)
    return 1


def cmd_eval(args) -> int:
    from bwa.assistant import evaluate
    from bwa.assistant.llm import ModelUnavailable

    try:
        con, context, fewshot, client = _assistant_setup(args, with_docs=not args.no_docs)
    except ModelUnavailable as exc:
        return _model_error(exc)
    questions = evaluate.load_questions(Path(args.questions))[: args.limit or None]
    ablations = [
        name for name, on in (("no_docs", args.no_docs), ("no_fewshot", args.no_fewshot)) if on
    ]
    report = evaluate.run(
        questions,
        client=client,
        con=con,
        context=context,
        fewshot=None if args.no_fewshot else fewshot,
        label=args.label or "_".join(ablations) or "full",
        progress=_progress,
    )
    if not any(r["attempts"] for r in report["records"]):
        # Every call to the model failed: that is an outage, not a score. Do not write it.
        print(f"error: the model never answered: {report['records'][0]['error']}", file=sys.stderr)
        return 2
    path = evaluate.write_report(report, Path(args.out))
    print(
        f"execution accuracy {report['execution_accuracy']:.1%} strict, "
        f"{report['execution_accuracy_lenient']:.1%} lenient on {report['n']} questions -> {path}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bwa", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sample", help="write deterministic synthetic data")
    p.add_argument("--out", default=str(ROOT / "data" / "sample"))
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--broken", action="store_true", help="write an old-format file instead")
    p.set_defaults(fn=cmd_sample)

    p = sub.add_parser("download", help="download real trip, GBFS and weather data")
    p.add_argument("--start", default="2025-11", help="first month, YYYY-MM")
    p.add_argument("--end", default="2026-10", help="last month, YYYY-MM")
    p.add_argument("--out", default=str(ROOT / "data" / "raw"))
    p.add_argument("--skip-trips", action="store_true")
    p.add_argument("--skip-gbfs", action="store_true")
    p.add_argument("--skip-weather", action="store_true")
    p.set_defaults(fn=cmd_download)

    p = sub.add_parser("load", help="load landed files into raw (idempotent)")
    p.add_argument("--data-dir", default=str(ROOT / "data" / "raw"))
    p.add_argument("--db")
    p.set_defaults(fn=cmd_load)

    p = sub.add_parser("status", help="show the load manifest")
    p.add_argument("--db")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("results", help="regenerate docs/results from the warehouse")
    p.add_argument("--out", default=str(ROOT / "docs" / "results"))
    p.add_argument("--db")
    p.set_defaults(fn=cmd_results)

    p = sub.add_parser("ask", help="ask the warehouse a question in English")
    p.add_argument("question")
    p.add_argument("--db")
    p.set_defaults(fn=cmd_ask)

    p = sub.add_parser("eval", help="evaluate the Text-to-SQL assistant")
    p.add_argument("--questions", default=str(ROOT / "eval" / "questions.yml"))
    p.add_argument("--out", default=str(ROOT / "docs" / "results"))
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--no-docs", action="store_true", help="ablation: types only, no descriptions")
    p.add_argument("--no-fewshot", action="store_true", help="ablation: no worked examples")
    p.add_argument("--label", default="")
    p.add_argument("--db")
    p.set_defaults(fn=cmd_eval)

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
