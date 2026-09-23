import argparse
import os
from datetime import datetime

from . import config, db
from .digest import build_digest
from .sources import futu, udn, yahoo

DIGESTS_DIR = os.path.join(config.BASE_DIR, "data", "digests")
ANALYSES_DIR = os.path.join(config.BASE_DIR, "data", "analyses")


def scrape_all(limit: int = 20) -> None:
    conn = db.get_connection()
    inserted = 0

    for url in udn.fetch_article_links(limit=limit):
        try:
            article = udn.fetch_article(url)
            if db.upsert_document(conn, **article):
                inserted += 1
        except Exception as e:
            print(f"[udn] 失敗 {url}: {e}")

    try:
        for article in yahoo.fetch_articles(limit=limit):
            if db.upsert_document(conn, **article):
                inserted += 1
    except Exception as e:
        print(f"[yahoo] 失敗: {e}")

    try:
        for article in futu.fetch_articles(limit=limit):
            if db.upsert_document(conn, **article):
                inserted += 1
    except Exception as e:
        print(f"[futu] 失敗: {e}")

    conn.close()
    print(f"新增 {inserted} 筆資料")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    scrape_parser = sub.add_parser("scrape")
    scrape_parser.add_argument("--limit", type=int, default=20, help="每個來源最多抓幾篇")
    digest_parser = sub.add_parser("digest")
    digest_parser.add_argument("--days", type=int, default=14)
    digest_parser.add_argument("--source", default=None)
    digest_parser.add_argument(
        "--output",
        nargs="?",
        const="__auto__",
        default=None,
        help="存成檔案；不接路徑就自動存到 data/digests/ 底下,檔名帶日期",
    )
    analyze_parser = sub.add_parser("analyze")
    analyze_parser.add_argument("--days", type=int, default=14)
    analyze_parser.add_argument("--source", default=None)
    analyze_parser.add_argument(
        "--output",
        nargs="?",
        const="__auto__",
        default=None,
        help="除了印出來,額外存成檔案；不接路徑就自動存到 data/analyses/ 底下,檔名帶日期",
    )
    analyses_parser = sub.add_parser("analyses")
    analyses_parser.add_argument("--limit", type=int, default=10, help="列出最近幾筆")
    analyses_parser.add_argument("--show", type=int, default=None, help="印出指定 id 的完整分析內容")
    ollama_parser = sub.add_parser("ollama-analyze")
    ollama_parser.add_argument("--days", type=int, default=14)
    ollama_parser.add_argument("--source", default=None)
    ollama_parser.add_argument(
        "--output",
        nargs="?",
        const="__auto__",
        default=None,
        help="除了印出來,額外存成檔案；不接路徑就自動存到 data/analyses/ 底下,檔名帶日期",
    )
    ollama_runs_parser = sub.add_parser("ollama-runs")
    ollama_runs_parser.add_argument("--limit", type=int, default=10, help="列出最近幾筆")
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument(
        "--id", type=int, required=True, help="要驗證哪一筆 ollama_runs 的 id（ollama-analyze 印出來的那個 id）"
    )
    review_parser = sub.add_parser("review")
    review_parser.add_argument(
        "--id", type=int, required=True, help="要覆核哪一筆 ollama_runs 的 id(要先跑過 validate 才有東西可以覆核)"
    )
    review_parser.add_argument("--threshold", type=int, default=None, help="低於幾分要記進 log,預設用 review_log.SCORE_LOG_THRESHOLD")

    args = parser.parse_args()
    if args.command == "scrape":
        scrape_all(limit=args.limit)
    elif args.command == "digest":
        text = build_digest(days=args.days, source=args.source)
        if args.output is None:
            print(text)
        else:
            path = args.output
            if path == "__auto__":
                os.makedirs(DIGESTS_DIR, exist_ok=True)
                date_str = datetime.now().strftime("%Y%m%d_%H%M")
                source_part = args.source or "all"
                path = os.path.join(DIGESTS_DIR, f"digest_{date_str}_{args.days}d_{source_part}.md")
            else:
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"已存到 {path}")
    elif args.command == "analyze":
        from .analyze import prepare_analysis

        result = prepare_analysis(days=args.days, source=args.source)
        print(f"已組出分析 prompt（涵蓋 {result['document_count']} 筆新聞),不會呼叫任何模型。")
        print("請把下面全部內容複製貼給 Claude,或直接用 `claude -p` 帶入這個檔案（見 run.md）：\n")
        print(result["prompt"])

        if args.output is not None:
            path = args.output
            if path == "__auto__":
                os.makedirs(ANALYSES_DIR, exist_ok=True)
                date_str = datetime.now().strftime("%Y%m%d_%H%M")
                source_part = args.source or "all"
                path = os.path.join(ANALYSES_DIR, f"prompt_{date_str}_{args.days}d_{source_part}.md")
            else:
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(result["prompt"])
            print(f"\n已存到 {path}")
    elif args.command == "analyses":
        conn = db.get_connection()
        if args.show is not None:
            row = db.get_analysis(conn, args.show)
            if row is None:
                print(f"找不到 id={args.show} 的分析紀錄")
            else:
                _id, created_at, days_window, model, document_count, output_text = row
                print(f"# 第 {_id} 筆　{created_at}　{model}　{days_window} 天　{document_count} 筆新聞\n")
                print(output_text)
        else:
            for row in db.list_analyses(conn, limit=args.limit):
                _id, created_at, days_window, model, document_count = row
                print(f"[{_id}] {created_at}　{model}　{days_window}天　{document_count}筆新聞")
        conn.close()
    elif args.command == "ollama-analyze":
        from .analyze_ollama import run_ollama_analysis

        result = run_ollama_analysis(days=args.days, source=args.source)
        mem_gb = result["peak_memory_bytes"] / 1024**3
        vram_gb = result["peak_vram_bytes"] / 1024**3
        print(
            f"分析完成（第 {result['id']} 筆,涵蓋 {result['document_count']} 筆新聞,"
            f"耗時 {result['duration_seconds']:.1f} 秒)"
        )
        print(f"記憶體峰值：{mem_gb:.2f} GB（VRAM {vram_gb:.2f} GB)\n")
        print(f"總覽：{result['overview']}")
        print(f"傾向：{result['sentiment']}")

        if args.output is not None:
            file_text = (
                f"# Ollama 市場判斷（{args.days} 天,{result['document_count']} 筆新聞)\n\n"
                f"總覽：{result['overview']}\n"
                f"傾向：{result['sentiment']}\n\n"
                f"---\n"
                f"模型：{config.OLLAMA_MODEL}\n"
                f"執行時間：{result['duration_seconds']:.1f} 秒\n"
                f"記憶體峰值：{mem_gb:.2f} GB（VRAM {vram_gb:.2f} GB)\n"
            )
            path = args.output
            if path == "__auto__":
                os.makedirs(ANALYSES_DIR, exist_ok=True)
                date_str = datetime.now().strftime("%Y%m%d_%H%M")
                source_part = args.source or "all"
                path = os.path.join(ANALYSES_DIR, f"ollama_{date_str}_{args.days}d_{source_part}.md")
            else:
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(file_text)
            print(f"\n已存到 {path}")
    elif args.command == "ollama-runs":
        conn = db.get_connection()
        for row in db.list_ollama_runs(conn, limit=args.limit):
            (
                _id,
                created_at,
                days_window,
                document_count,
                overview,
                sentiment,
                duration_seconds,
                peak_memory_bytes,
                peak_vram_bytes,
            ) = row
            mem_gb = (peak_memory_bytes or 0) / 1024**3
            print(
                f"[{_id}] {created_at}　{days_window}天　{document_count}筆　{sentiment}　"
                f"{duration_seconds:.1f}秒　記憶體{mem_gb:.2f}GB"
            )
            print(f"     {overview}")
        conn.close()
    elif args.command == "validate":
        from .validation import run_validation

        result = run_validation(args.id)
        print(f"驗證完成（針對 ollama_run id={args.id},裁判模型：{config.OLLAMA_JUDGE_MODEL}）")

        overall = result["overall"]
        if overall["accuracy"] is None:
            print(f"整體準確率：無法計算（{overall['excluded']} 筆全部解析失敗)")
        else:
            print(
                f"整體準確率：{overall['accuracy']:.1%}"
                f"（{overall['n']} 筆可用,排除 {overall['excluded']} 筆解析失敗)"
            )

        for source, stats in result["by_source"].items():
            if stats["accuracy"] is None:
                print(f"  [{source}] 無法計算（{stats['excluded']} 筆全部解析失敗)")
            else:
                print(
                    f"  [{source}] {stats['accuracy']:.1%}"
                    f"（{stats['n']} 筆可用,排除 {stats['excluded']} 筆解析失敗)"
                )
    elif args.command == "review":
        from .review_log import SCORE_LOG_THRESHOLD, run_review_log

        threshold = args.threshold if args.threshold is not None else SCORE_LOG_THRESHOLD
        result = run_review_log(args.id, threshold=threshold)
        if result["flagged"] == 0:
            print(f"針對 ollama_run id={args.id}：沒有低於 {threshold} 分的樣本")
        else:
            print(f"針對 ollama_run id={args.id}：{result['flagged']} 筆低於 {threshold} 分,已寫進 {result['log_path']}")


if __name__ == "__main__":
    main()
