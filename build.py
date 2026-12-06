"""CLI entry point for building and previewing 7DL Lore Wiki."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

from generator.loader import load_wiki_site
from generator.renderer import render_wiki_site


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Сборка статической вики по лору «7 Дней Лета: Lost Alpha»"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Считать предупреждения разметки и метаданных ошибками сборки",
    )
    parser.add_argument(
        "--strict-links",
        action="store_true",
        help="Завершать сборку с ошибкой при наличии красных (неразрешённых) ссылок",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Запустить локальный веб-сервер после сборки (http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Порт для --serve (по умолчанию 8000)",
    )
    args = parser.parse_args(argv)

    root_dir = Path(__file__).resolve().parent
    try:
        site = load_wiki_site(root_dir, strict=args.strict)
        render_wiki_site(site, root_dir)
    except Exception as exc:
        print(f"[ОШИБКА СБОРКИ] {exc}", file=sys.stderr)
        return 1

    print(
        f"Готово: собрано {len(site.pages)} статей, "
        f"{len(site.categories)} категорий -> {root_dir / 'docs'}"
    )
    if site.warnings and not args.strict:
        print(f"Предупреждения ({len(site.warnings)}):")
        for w in site.warnings:
            print(f"  - {w}")

    if site.missing_links:
        print(f"Красные ссылки (запланированные статьи: {len(site.missing_links)}):")
        for target, refs in site.missing_links.items():
            ref_slugs = ", ".join(p.slug for p in refs)
            print(f"  - [[{target}]] <- {ref_slugs}")
        if args.strict_links:
            print(
                "[ОШИБКА] Задан флаг --strict-links, найдены неразрешённые ссылки.",
                file=sys.stderr,
            )
            return 1

    if args.serve:
        docs_dir = root_dir / "docs"
        handler = partial(SimpleHTTPRequestHandler, directory=str(docs_dir))
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
        print(f"Локальный сервер запущен: http://127.0.0.1:{args.port}/ (Ctrl+C для выхода)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nСервер остановлен.")
            server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
