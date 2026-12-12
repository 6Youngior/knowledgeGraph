"""Build the course archive and reproduce the final experiments offline."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from hashlib import sha256 as digest
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

from audit_filing_financials import audit as audit_filing_financials
from expand_business_graph import expanded_payload
from final_benchmark import archive, load_json, sha256
from final_graph import INDUSTRY_REFRESH, PEER_DISCLOSURES, peer_graph_payload
from final_graph_extract import ROOT, checked_pages, cleaned_path
from filing_archive import archive_directory, normalized
from filing_financials import FILE as FILING_FINANCIALS_FILE
from peer_financial_benchmark import RESULT as PEER_FINANCIAL_RESULT
from workflow_benchmark import HOLDOUT, MODES, answers_by_case, dump, hashlib_manifest


MARKET = Path(".fingraph/market/ai-a-share")
REPRO = Path(".fingraph/reproduction")
CORPUS = REPRO / "filings"
GRAPH = Path("data/final_graph/graph.json")
AUDIT = GRAPH.with_name("audit_results.json")
RESEARCH_GRAPH = GRAPH.with_name("research_graph.json")
SUPPLEMENT = GRAPH.with_name("reviewed_supplement.json")
NEW_DISCLOSURES = GRAPH.with_name(PEER_DISCLOSURES)
FILING_FINANCIALS = Path("data") / FILING_FINANCIALS_FILE
PEER_FINANCIAL_STUDY = Path("data") / PEER_FINANCIAL_RESULT
FORECAST = Path("data/final_forecast")
STUDIES = {
    "workflow": Path("data/final_benchmark/workflow_results.json"),
    "workflow-paired": Path("data/final_benchmark/matched_results.json"),
    "workflow-holdout": Path("data/final_benchmark/holdout_results.json"),
}
HOLDOUT_CITATIONS = Path("data/final_benchmark/holdout_citations.json")
FORECAST_FILES = ("forecast.json", "history.json", "outcomes.json")
RESEARCH_FORECAST = FORECAST / "research_graph_experiment.json"
PEER_CONTROLS = FORECAST / "peer_controls.json"
FILING_FORECAST = FORECAST / "filing_forecast_experiment.json"
SCHEMA = "fingraph-course-release-v1"


def market_files(expected_hash):
    source = (ROOT / MARKET).resolve()
    manifest = source / "manifest.json"
    if sha256(manifest) != expected_hash:
        raise ValueError("锁定行情清单与发布结果不一致。")
    files = [manifest]
    for entry in load_json(manifest)["series"]:
        file = (source / entry["relative_path"]).resolve()
        if not file.is_relative_to(source) or not file.is_file() or sha256(file) != entry["file_sha256"]:
            raise ValueError(f"行情文件校验失败：{entry['relative_path']}")
        files.append(file)
    return files


def checked_archive(source, graph, workflow):
    reports = archive(source, {company["symbol"] for company in graph["companies"]})
    if len(reports) != graph["stats"]["input_reports"] or hashlib_manifest(reports) != workflow["source_manifest_sha256"]:
        raise ValueError("财报来源清单与发布结果不一致。")
    return reports


def response_files(source, workflow):
    saved = {(run["as_of"], run["mode"]): run for run in workflow["runs"]}
    for batch in workflow["batches"]:
        day = batch["as_of"]
        for mode in workflow.get("modes", MODES):
            _, run = answers_by_case(source, batch, mode)
            if run != saved[day, mode]:
                raise ValueError(f"已记录的回答与发布结果不一致：{day} {mode}")
            if run["status"] == "not_run":
                continue
            record = source / f"{day}-{mode}-run.json"
            yield record
            if load_json(record)["status"] == "completed":
                yield source / f"{day}-{mode}-response.json"


def pack(revision, destination):
    tree = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", revision + "^{tree}"], cwd=ROOT, text=True,
    ).strip()
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".course-release-", dir=destination.parent) as temp:
        candidate = Path(temp) / destination.name
        subprocess.run(["git", "archive", "--format=zip", "--output", candidate, tree], cwd=ROOT, check=True)
        with ZipFile(candidate, "a", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
            names = bundle.namelist()
            if "code/course_release.py" not in names or any(
                path.startswith((".fingraph/", ".git/", "docs/add/")) or
                path == ".env" or (path.startswith(".env.") and path != ".env.example")
                for path in names
            ):
                raise ValueError("请选择包含复现入口、排除本地配置和缓存的 Git 版本。")
            graph = json.loads(bundle.read(GRAPH.as_posix()))
            if RESEARCH_GRAPH.as_posix() in names:
                expanded = json.loads(bundle.read(RESEARCH_GRAPH.as_posix()))
                if (digest(bundle.read(GRAPH.as_posix())).hexdigest() != expanded["base_graph_sha256"] or
                    digest(bundle.read(SUPPLEMENT.as_posix())).hexdigest() != expanded["reviewed_supplement_sha256"]):
                    raise ValueError("研究图谱与原图谱或补录引文不一致。")
            forecast = json.loads(bundle.read((FORECAST / "forecast.json").as_posix()))
            studies = {name: json.loads(bundle.read(path.as_posix())) for name, path in STUDIES.items()
                       if name != "workflow-holdout" or path.as_posix() in names}
            if "workflow-holdout" in studies:
                reviewed = digest(bundle.read(HOLDOUT_CITATIONS.as_posix())).hexdigest()
                if reviewed != studies["workflow-holdout"]["citation_review_sha256"]:
                    raise ValueError("新题引文复核记录与发布结果不一致。")

            files = market_files(forecast["source_manifest_sha256"])
            for file in files:
                name = MARKET / file.relative_to(files[0].parent)
                bundle.write(file, name.as_posix())

            reports = checked_archive(ROOT / ".fingraph/corpus", graph, studies["workflow"])
            rows = []
            for source_id, (directory, report) in reports.items():
                checked_pages(directory, report)
                page_name = "pages/" + digest(source_id.encode("utf-8")).hexdigest() + ".jsonl"
                bundle.write(cleaned_path(directory, report["pages_file"]), (CORPUS / "reports" / page_name).as_posix())
                rows.append({**report, "pages_file": page_name, "text_file": None})
            bundle.writestr((CORPUS / "reports/documents.jsonl").as_posix(), "".join(
                json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows
            ))

            for name, study in studies.items():
                if hashlib_manifest(reports) != study["source_manifest_sha256"]:
                    raise ValueError(f"对照记录 {name} 的财报清单校验失败。")
                for file in response_files(ROOT / ".fingraph/final" / name, study):
                    bundle.write(file, (REPRO / name / file.name).as_posix())
            bundle.writestr((REPRO / "release.json").as_posix(), json.dumps({
                "schema": SCHEMA, "source_tree": tree, "forecast_build": forecast["build_id"],
                "market_series": len(files) - 1, "filing_reports": len(reports),
            }, ensure_ascii=False, indent=2) + "\n")
        candidate.replace(destination)
    print(f"{destination}  ({destination.stat().st_size / (1024 * 1024):.1f} MiB)", flush=True)


def run_local(work, label, script, *arguments):
    log_path = work / f"{label}.log"
    print(label, flush=True)
    with log_path.open("wb") as log:
        result = subprocess.run([sys.executable, ROOT / "code" / script, *arguments], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT,
                                env={**os.environ, "PYTHONUTF8": "1", "FINGRAPH_OFFLINE": "1",
                                     "PYTHON_DOTENV_DISABLED": "1"})
    if result.returncode:
        tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-18:])
        raise RuntimeError(f"运行失败，详见 {log_path}\n{tail}")


def match_file(actual, reference):
    if sha256(actual) != sha256(reference):
        raise ValueError(f"重建文件与发布版不一致：{actual.name}，结果见 {actual.parent}")


def forecast_receipt(folder):
    result = load_json(folder / "forecast.json")
    evaluation = result["evaluation"]
    backtest = evaluation["backtest"]
    return {
        "build_id": result["build_id"],
        "market_as_of": result["market_as_of"],
        "market_manifest_sha256": result["source_manifest_sha256"],
        "graph_sha256": evaluation["historical_graph"]["source_sha256"],
        "segments": evaluation["segments"],
        "metrics": evaluation["metrics"],
        "trading_period": [backtest["start"], backtest["end"]],
        "trading_summary": backtest["summary"],
        "files": {name: sha256(folder / name) for name in FORECAST_FILES},
    }


def without_local_times(result):
    # Archived CLI times describe the recorded runs; just the local recomputation is newly timed.
    replay = {key: value for key, value in result.items() if key not in {"graph_warmup_ms", "bm25_index_ms", "graph_ms"}}
    replay["batches"] = [{key: value for key, value in batch.items() if key != "retrieval_query_ms"}
                         for batch in result["batches"]]
    return replay


def verify_study(work, name, reference):
    workflow = load_json(ROOT / reference)
    local = work / name
    local.mkdir()
    bench = local / "inputs"
    prepare_options = ()
    score_options = ()
    if workflow.get("study") == HOLDOUT:
        prepare_options = ("--study", HOLDOUT)
        score_options = ("--citation-review", ROOT / HOLDOUT_CITATIONS)
    elif "guided_protocol_sha256" in workflow:
        prepare_options = ("--include-guided",)
    run_local(local, "重建对照题的输入", "workflow_benchmark.py", "prepare", "--corpus", ROOT / CORPUS,
              "--work", bench, *prepare_options)
    for file in response_files(ROOT / REPRO / name, workflow):
        shutil.copyfile(file, bench / file.name)
    scored = local / reference.name
    run_local(local, "按原题重算得分", "workflow_benchmark.py", "score", "--work", bench, "--output", scored,
              *score_options)
    if without_local_times(load_json(scored)) != without_local_times(workflow):
        raise ValueError(f"重新计分或输入指纹与发布版不一致：{scored}")
    return workflow["summary"]


def verify():
    release = load_json(ROOT / REPRO / "release.json")
    forecast = load_json(ROOT / FORECAST / "forecast.json")
    graph = load_json(ROOT / GRAPH)
    workflow = load_json(ROOT / STUDIES["workflow"])
    if release["schema"] != SCHEMA or release["forecast_build"] != forecast["build_id"]:
        raise ValueError("课程包与发布版本不一致。")
    inputs = market_files(forecast["source_manifest_sha256"])
    reports = checked_archive(ROOT / CORPUS, graph, workflow)
    if len(inputs) - 1 != release["market_series"] or len(reports) != release["filing_reports"]:
        raise ValueError("课程包输入清单数量不一致。")

    base = ROOT / ".fingraph/reproduction-check"
    base.mkdir(exist_ok=True)
    work = Path(mkdtemp(prefix="run-", dir=base))
    rebuilt_graph = work / GRAPH.name
    run_local(work, "重建带日期的业务图谱", "final_graph_extract.py", "--corpus", ROOT / CORPUS,
              "--output", rebuilt_graph)
    match_file(rebuilt_graph, ROOT / GRAPH)
    audit = work / AUDIT.name
    run_local(work, "逐条核查财报页码与抽取结果", "final_graph_audit.py", "--corpus", ROOT / CORPUS,
              "--graph", rebuilt_graph, "--output", audit)
    match_file(audit, ROOT / AUDIT)
    research_hash = {}
    financials_graph = rebuilt_graph
    if (ROOT / RESEARCH_GRAPH).is_file():
        expanded = work / RESEARCH_GRAPH.name
        run_local(work, "重建补齐财报证据的研究图谱", "expand_business_graph.py", "--base", rebuilt_graph,
                  "--corpus", ROOT / CORPUS, "--output", expanded)
        match_file(expanded, ROOT / RESEARCH_GRAPH)
        research_hash["research_graph_sha256"] = sha256(expanded)
        financials_graph = expanded
    if (ROOT / NEW_DISCLOSURES).is_file():
        print("核对同业查询新增的业务披露", flush=True)
        checked = expanded_payload(financials_graph, ROOT / NEW_DISCLOSURES, ROOT / CORPUS)
        actual = peer_graph_payload(ROOT / "data", include_refresh=False)
        if (sorted(actual["reports"], key=lambda row: (row["available_at"], row["id"])) != checked["reports"] or
            sorted(actual["observations"], key=lambda row: (row["available_at"], row["source_id"], row["category_id"])) != checked["observations"]):
            raise ValueError("同业查询的新披露和原始财报不一致。")
        research_hash["peer_disclosures_sha256"] = sha256(ROOT / NEW_DISCLOSURES)
    refresh_path = ROOT / GRAPH.with_name(INDUSTRY_REFRESH)
    if refresh_path.is_file():
        refreshed = expanded_payload(financials_graph, refresh_path, ROOT / CORPUS)
        refresh_review = load_json(refresh_path)
        refresh_keys = {(row["source_id"], row["category_id"]) for row in refresh_review["observations"]}
        refresh_ids = {item[0] for item in refresh_keys}
        actual = peer_graph_payload(ROOT / "data")

        def selected_reports(payload):
            return sorted((row for row in payload["reports"] if row["id"] in refresh_ids),
                          key=lambda row: row["id"])

        def selected_edges(payload):
            return sorted((row for row in payload["observations"]
                           if (row["source_id"], row["category_id"]) in refresh_keys),
                          key=lambda row: (row["source_id"], row["category_id"]))

        if selected_reports(actual) != selected_reports(refreshed) or selected_edges(actual) != selected_edges(refreshed):
            raise ValueError("产业补录披露与原始财报不一致。")
        research_hash["industry_refresh_sha256"] = sha256(refresh_path)
    if (ROOT / FILING_FINANCIALS).is_file():
        financials_output = work / FILING_FINANCIALS.name
        run_local(work, "从原始合并报表重建财务观察", "extract_filing_financials.py", "--corpus", ROOT / CORPUS,
                  "--graph", financials_graph, "--output", financials_output)
        match_file(financials_output, ROOT / FILING_FINANCIALS)
        research_hash["filing_financials_sha256"] = sha256(financials_output)
        print("核对合并报表原文、摘要金额与披露日期", flush=True)
        research_hash["filing_financials_audit"] = audit_filing_financials(ROOT / CORPUS, financials_graph, ROOT / "data")

    if (ROOT / PEER_FINANCIAL_STUDY).is_file():
        study = work / PEER_FINANCIAL_STUDY.name
        run_local(work, "复算同业财务文本检索对照与补录回归", "peer_financial_benchmark.py", "--corpus", ROOT / CORPUS,
                  "--output", study)
        match_file(study, ROOT / PEER_FINANCIAL_STUDY)
        research_hash["peer_financial_study_sha256"] = sha256(study)

    studies = {name: verify_study(work, name, file) for name, file in STUDIES.items()}

    outputs = work / "forecast"
    run_local(work, "复训五日预测并重跑交易模拟", "run_final_forecast.py", "--train", "--source", ROOT / MARKET,
              "--graph", rebuilt_graph, "--work", work / "training", "--output", outputs)
    for name in FORECAST_FILES:
        match_file(outputs / name, ROOT / FORECAST / name)
    if (ROOT / RESEARCH_FORECAST).is_file():
        research_outputs = work / "research-forecast"
        run_local(work, "用补齐证据的研究图谱重跑预测", "run_final_forecast.py", "--train", "--source", ROOT / MARKET,
                  "--graph", work / RESEARCH_GRAPH.name, "--work", work / "research-training", "--output", research_outputs)
        repeated = forecast_receipt(research_outputs)
        if repeated != load_json(ROOT / RESEARCH_FORECAST):
            raise ValueError("扩充研究图谱后的预测或交易模拟与发布记录不一致。")
        research_hash["research_forecast_sha256"] = repeated["files"]
    if (ROOT / PEER_CONTROLS).is_file():
        controls = work / PEER_CONTROLS.name
        run_local(work, "复算宽行业与置换同行对照", "run_peer_controls.py", "--source", ROOT / MARKET,
                  "--graph", work / RESEARCH_GRAPH.name, "--reference", ROOT / RESEARCH_FORECAST,
                  "--work", work / "peer-control-models", "--output", controls)
        match_file(controls, ROOT / PEER_CONTROLS)
        research_hash["peer_controls_sha256"] = sha256(controls)
    if (ROOT / FILING_FORECAST).is_file():
        filing_forecast = work / FILING_FORECAST.name
        run_local(work, "复算两个历史窗口的财报与业务图谱对照", "run_filing_forecast.py", "--source", ROOT / MARKET,
                  "--graph", work / RESEARCH_GRAPH.name, "--filings", work / FILING_FINANCIALS.name,
                  "--reference", work / PEER_CONTROLS.name, "--work", work / "filing-forecast-models", "--output", filing_forecast)
        match_file(filing_forecast, ROOT / FILING_FORECAST)
        research_hash["filing_forecast_sha256"] = sha256(filing_forecast)
    dump(work / "verified.json", {
        **release, **research_hash, "graph_sha256": sha256(rebuilt_graph), "audit_sha256": sha256(audit),
        "studies": studies, "forecast_sha256": {name: sha256(outputs / name) for name in FORECAST_FILES},
    })
    print(f"图谱、抽取核验、对照题输入及得分、预测实验均已核对。\n验证记录已写入 {work}", flush=True)


async def verify_tools():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    reference = ROOT / STUDIES["workflow-holdout"]
    tasks = load_json(reference.with_name("holdout_tasks.json"))["cases"]
    cases = load_json(reference)["cases"]
    market_as_of = load_json(ROOT / FORECAST / "forecast.json")["market_as_of"]
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "code/mcp_server.py"), "--data-dir", str(ROOT / "data"), "--as-of", market_as_of],
        cwd=ROOT,
        env={**os.environ, "PYTHONUTF8": "1", "FINGRAPH_OFFLINE": "1", "PYTHON_DOTENV_DISABLED": "1"},
    )
    counts = {"questions": 0, "graph_references": 0, "filing_references": 0, "future_reads_rejected": 0}
    async with stdio_client(server) as (receive, send), ClientSession(receive, send) as session:
        await session.initialize()
        for task in tasks:
            key, day = task["id"], task["as_of"]
            symbols = [candidate["symbol"] for candidate in task["candidates"]]
            results = cases[key]["results"]
            arguments = {"as_of": day, "business": task["category_id"], "candidates": symbols}
            graph_result = await call_tool(session, key, "historical_peer_review", arguments)
            initial = [row["symbol"] for row in graph_result["ranked"]]
            saved = results["guided"]
            expected_symbols = saved["expected_order"]
            if initial != [symbol for symbol in expected_symbols if symbol in initial]:
                raise ValueError(f"{key} 的图谱查询包含意外公司或排序不同。")
            supplements = [{field: row[field] for field in ("symbol", "source_id", "page", "quote")}
                           for row in saved["rows"] if row["symbol"] not in initial and row["citation_supports_business"]]
            ranked = await call_tool(session, key, "historical_peer_review", {
                **arguments, "confirmed_filings": supplements,
            })
            if ([ranked["start_date"], ranked["end_date"]] != cases[key]["price_dates"] or
                [row["symbol"] for row in ranked["ranked"]] != expected_symbols or
                set(ranked["without_evidence"]) != set(symbols) - set(expected_symbols)):
                raise ValueError(f"{key} 的候选、顺序或交易日不一致。")
            for row, expected in zip(ranked["ranked"], saved["rows"], strict=True):
                actual, change = row["five_day_change_pct"], expected["actual_change_pct"]
                if actual != change and (actual is None or change is None or
                                         not math.isclose(actual, change, abs_tol=1e-9, rel_tol=0)):
                    raise ValueError(f"{key} 的 {row['symbol']} 行情计算与保存的结果不同。")
                evidence = row["evidence"]
                selection = {"symbol": row["symbol"], "source_id": evidence["source_id"], "page": evidence["page"]}
                page = await call_tool(session, key, "read_historical_filing", {"as_of": day, **selection})
                if (page["available_at"] != evidence["available_at"] or page["available_at"] > day or
                    evidence["url"] != f"{page['url']}#page={page['page']}" or
                    normalized(evidence["quote"]) not in normalized(page["text"])):
                    raise ValueError(f"{key} 的 {row['symbol']} 引文、日期或出处不一致。")
                field = "filing_references" if evidence.get("origin") == "filing_search" else "graph_references"
                counts[field] += 1
                before = (date.fromisoformat(page["available_at"]) - timedelta(days=1)).isoformat()
                future = await session.call_tool("read_historical_filing", {"as_of": before, **selection})
                if not future.isError or "not in the supplied snapshot" not in future.content[0].text:
                    raise ValueError(f"{key} 的 {row['symbol']} 财报未通过公开日期检查。")
                counts["future_reads_rejected"] += 1
            counts["questions"] += 1
    print(json.dumps(counts, ensure_ascii=False, indent=2))


async def call_tool(session, case_id, name, arguments):
    result = await session.call_tool(name, arguments)
    if result.isError:
        raise ValueError(f"{case_id} 的 {name} 查询失败：{result.content[0].text}")
    return result.structuredContent or json.loads(result.content[0].text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    package = commands.add_parser("pack", help="将 Git 源码、发布工件和本地冻结输入打包。")
    package.add_argument("--revision", default="HEAD")
    package.add_argument("--output", type=Path, default=ROOT / "docs/final/FinGragh-期末复现包.zip")
    commands.add_parser("verify", help="从解压目录离线重建和复核结果。")
    commands.add_parser("verify-tools", help="用已保存的同业证据检查 FinGragh 的 MCP 工具及历史日期限制。")
    args = parser.parse_args(argv)
    if args.operation == "pack":
        pack(args.revision, args.output)
    elif args.operation == "verify":
        if not (ROOT / REPRO / "release.json").is_file():
            parser.exit(1, "没有找到期末复现包的归档清单。请解压完整复现包后运行 verify；GitHub 源码 ZIP 只能离线演示。\n")
        verify()
    else:
        corpus = archive_directory(ROOT)
        if not any(p.is_file() for p in corpus.glob("*/documents.jsonl")):
            parser.exit(1, "没有找到财报逐页文本。请解压完整期末复现包，或准备已验证的本地财报归档后运行 verify-tools。网页离线演示不需要这些文本。\n")
        try:
            asyncio.run(verify_tools())
        except ModuleNotFoundError as exc:
            if exc.name != "mcp":
                raise
            parser.exit(1, "缺少 MCP 依赖。请先用当前的 Python 安装 code/requirements-agent.txt，再运行 verify-tools。\n")


if __name__ == "__main__":
    main()
