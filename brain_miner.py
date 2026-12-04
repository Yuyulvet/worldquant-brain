"""A small, offline research queue for WorldQuant BRAIN beginners.

It generates hypotheses and organizes manually entered BRAIN results.
It does not log in to BRAIN, simulate, or submit alphas.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CANDIDATES = ROOT / "candidates.csv"
RESULTS = ROOT / "results.csv"
REPORT = ROOT / "shortlist.csv"

CANDIDATE_COLUMNS = [
    "candidate_id", "family", "hypothesis", "expression", "region",
    "universe", "delay", "neutralization", "decay", "truncation",
]
RESULT_COLUMNS = [
    "candidate_id", "sharpe", "fitness", "turnover", "oos_sharpe",
    "annual_sharpes", "self_correlation", "platform_checks", "failure_reason", "notes",
]
REPORT_COLUMNS = CANDIDATE_COLUMNS + RESULT_COLUMNS[1:] + ["tier", "robust_score", "next_action"]


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def hypotheses() -> list[tuple[str, str, str]]:
    ideas: list[tuple[str, str, str]] = []
    for window in (3, 5, 10):
        ideas.append((
            "short_reversal",
            f"过去{window}日下跌较多的股票，下一期可能反弹",
            f"rank(-ts_sum(returns, {window}))",
        ))
    for window in (20, 40, 60):
        ideas.append((
            "medium_momentum",
            f"过去{window}日上涨较多的股票，趋势可能延续",
            f"rank(ts_sum(returns, {window}))",
        ))
    for return_window in (3, 5):
        for volume_window in (20, 60):
            ideas.append((
                "volume_reversal",
                f"过去{return_window}日下跌且成交量高于{volume_window}日均量时，可能出现反弹",
                f"rank(-ts_sum(returns, {return_window}) * (volume / ts_mean(volume, {volume_window})))",
            ))
    return ideas


def make_candidate(family: str, hypothesis: str, expression: str, args: argparse.Namespace) -> dict[str, str]:
    settings = [args.region, args.universe, str(args.delay), args.neutralization, str(args.decay), str(args.truncation)]
    identity = "|".join([expression, *settings])
    candidate_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
    return dict(zip(CANDIDATE_COLUMNS, [candidate_id, family, hypothesis, expression, *settings]))


def generate(args: argparse.Namespace) -> None:
    existing_candidates = read_rows(CANDIDATES)
    by_id = {row["candidate_id"]: row for row in existing_candidates}
    for family, hypothesis, expression in hypotheses():
        candidate = make_candidate(family, hypothesis, expression, args)
        by_id.setdefault(candidate["candidate_id"], candidate)
    candidates = list(by_id.values())
    write_rows(CANDIDATES, CANDIDATE_COLUMNS, candidates)

    existing_results = read_rows(RESULTS)
    result_by_id = {row["candidate_id"]: row for row in existing_results}
    for candidate in candidates:
        result_by_id.setdefault(candidate["candidate_id"], {"candidate_id": candidate["candidate_id"]})
    results = [result_by_id[candidate["candidate_id"]] for candidate in candidates]
    write_rows(RESULTS, RESULT_COLUMNS, results)
    print(f"候选: {len(candidates)} 条；新建: {len(candidates) - len(existing_candidates)} 条")
    print(f"候选文件: {CANDIDATES}\n回测记录: {RESULTS}")


def log_result(args: argparse.Namespace) -> None:
    """Save one observed simulation with its exact expression and settings."""
    candidate = make_candidate(args.family, args.hypothesis, args.expression, args)
    candidate_id = candidate["candidate_id"]
    candidates = read_rows(CANDIDATES)
    candidate_by_id = {row["candidate_id"]: row for row in candidates}
    candidate_by_id.setdefault(candidate_id, candidate)
    write_rows(CANDIDATES, CANDIDATE_COLUMNS, list(candidate_by_id.values()))

    results = read_rows(RESULTS)
    result_by_id = {row["candidate_id"]: row for row in results}
    result = result_by_id.setdefault(candidate_id, {"candidate_id": candidate_id})
    supplied = {
        "sharpe": args.sharpe, "fitness": args.fitness,
        "turnover": args.turnover, "oos_sharpe": args.oos_sharpe,
        "annual_sharpes": args.annual_sharpes,
        "self_correlation": args.self_correlation,
        "platform_checks": args.platform_checks,
        "failure_reason": args.failure_reason, "notes": args.notes,
    }
    result.update({key: str(value) for key, value in supplied.items() if value is not None})
    write_rows(RESULTS, RESULT_COLUMNS, list(result_by_id.values()))
    print(f"已记录候选 {candidate_id}: {args.expression}")


def number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def annual_values(value: str | None) -> list[float] | None:
    if not value or not value.strip():
        return None
    values = [number(piece) for piece in value.split(";")]
    return None if any(item is None for item in values) else [item for item in values if item is not None]


def assess(result: dict[str, str]) -> tuple[str, str, str]:
    checks = (result.get("platform_checks") or "").strip().upper()
    failure_reason = (result.get("failure_reason") or "").lower()
    sharpe = number(result.get("sharpe"))
    fitness = number(result.get("fitness"))
    turnover = number(result.get("turnover"))
    oos = number(result.get("oos_sharpe"))
    annual = annual_values(result.get("annual_sharpes"))

    if checks == "FAIL":
        return "reject", "", "查看平台失败原因，修改经济假设或研究设定"
    if oos is not None and oos <= 0:
        return "reject", str(oos), "样本外结果非正，优先排查过拟合"
    if annual is not None and annual and min(annual) <= 0:
        return "review", str(min(annual)), "检查表现不佳的年份和市场环境"
    if sharpe is None or fitness is None or turnover is None:
        return "untested", "", "在 BRAIN 回测并填写 Sharpe、Fitness、换手率"
    if "needs improvement" in failure_reason:
        return "review", str(sharpe), "TRAIN 标记 Needs Improvement，先分析弱年和换手率"
    if checks != "PASS":
        return "review", str(sharpe), "运行并记录平台提交检查"
    if oos is None or not annual:
        return "review", str(sharpe), "补充样本外和逐年稳健性记录"
    robust = min([sharpe, oos, *annual])
    return "promising", f"{robust:.4f}", "人工复核逻辑、相关性和平台最新规则"


def shortlist(_args: argparse.Namespace) -> None:
    candidates = read_rows(CANDIDATES)
    if not candidates:
        raise SystemExit("没有候选。请先运行 generate。")
    results = {row["candidate_id"]: row for row in read_rows(RESULTS)}
    rows = []
    for candidate in candidates:
        result = results.get(candidate["candidate_id"], {})
        tier, score, action = assess(result)
        rows.append({**candidate, **result, "tier": tier, "robust_score": score, "next_action": action})
    priority = {"promising": 0, "review": 1, "untested": 2, "reject": 3}
    rows.sort(key=lambda row: (priority[row["tier"]], -(number(row["robust_score"]) or -9999)))
    write_rows(REPORT, REPORT_COLUMNS, rows)
    counts = Counter(row["tier"] for row in rows)
    print("分类: " + ", ".join(f"{key}={counts[key]}" for key in priority))
    print(f"筛选报告: {REPORT}")


def main() -> None:
    parser = argparse.ArgumentParser(description="BRAIN 因子候选生成和人工回测记录工具")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate", help="生成候选并同步回测记录表")
    create.add_argument("--region", required=True, help="按你的 BRAIN 账户选择，例如 USA")
    create.add_argument("--universe", required=True, help="按你的 BRAIN 账户选择，例如 TOP3000")
    create.add_argument("--delay", type=int, default=1)
    create.add_argument("--neutralization", default="SUBINDUSTRY")
    create.add_argument("--decay", type=int, default=4)
    create.add_argument("--truncation", type=float, default=0.08)
    create.set_defaults(func=generate)
    log = commands.add_parser("log", help="按实际回测设定登记一条候选及其结果")
    log.add_argument("--expression", required=True)
    log.add_argument("--family", required=True)
    log.add_argument("--hypothesis", required=True)
    log.add_argument("--region", required=True)
    log.add_argument("--universe", required=True)
    log.add_argument("--delay", type=int, default=1)
    log.add_argument("--neutralization", default="SUBINDUSTRY")
    log.add_argument("--decay", type=int, default=4)
    log.add_argument("--truncation", type=float, default=0.08)
    log.add_argument("--sharpe", type=float)
    log.add_argument("--fitness", type=float)
    log.add_argument("--turnover", type=float)
    log.add_argument("--oos-sharpe", type=float)
    log.add_argument("--annual-sharpes")
    log.add_argument("--self-correlation", type=float)
    log.add_argument("--platform-checks", choices=("PASS", "FAIL", "UNKNOWN"))
    log.add_argument("--failure-reason")
    log.add_argument("--notes")
    log.set_defaults(func=log_result)
    review = commands.add_parser("shortlist", help="读取结果并生成筛选报告")
    review.set_defaults(func=shortlist)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
