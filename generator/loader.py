"""Load site configuration, parse Markdown articles, and build the link graph."""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any
import yaml

from .markdown_wiki import (
    LinkResolution,
    ParseContext,
    TocItem,
    WikiMarkdownParser,
    slugify_ru,
    strip_markdown_plain,
)


@dataclass
class Page:
    slug: str
    title: str
    section: str
    page_type: str
    spoiler_level: str
    status: str
    summary: str
    aliases: list[str]
    categories: list[str]
    navbox_ids: list[str]
    quote: dict[str, Any] | None
    infobox: dict[str, Any] | None
    body_md: str
    source_path: Path
    reading_minutes: int
    body_html: str = ""
    footnotes_html: str = ""
    toc: list[TocItem] = field(default_factory=list)
    outgoing_slugs: list[str] = field(default_factory=list)
    missing_targets: list[str] = field(default_factory=list)
    backlinks: list["Page"] = field(default_factory=list)
    rendered_infobox: dict[str, Any] | None = None
    rendered_quote: dict[str, str] | None = None
    rendered_summary_html: str = ""
    warnings: list[str] = field(default_factory=list)
    created_sort_key: tuple[float, float] = (0.0, 0.0)


@dataclass
class CategoryInfo:
    name: str
    slug: str
    pages: list[Page] = field(default_factory=list)


@dataclass
class WikiSite:
    config: dict[str, Any]
    pages: list[Page]
    pages_by_slug: dict[str, Page]
    sections_by_id: dict[str, dict[str, Any]]
    pages_by_section: dict[str, list[Page]]
    categories: dict[str, CategoryInfo]
    missing_links: dict[str, list[Page]]
    warnings: list[str]


def _load_git_added_timestamps(root_dir: Path) -> dict[str, float]:
    """Return mapping of content rel-path (posix) -> earliest git add commit timestamp."""
    try:
        proc = subprocess.run(
            [
                "git",
                "-c",
                "core.quotepath=false",
                "log",
                "--diff-filter=A",
                "--name-only",
                "--format=COMMIT:%at",
                "--",
                "content",
            ],
            cwd=root_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return {}
    if proc.returncode != 0 or not proc.stdout:
        return {}

    git_added: dict[str, float] = {}
    current_ts: float | None = None
    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("COMMIT:"):
            try:
                current_ts = float(line[7:].strip())
            except ValueError:
                current_ts = None
            continue
        if current_ts is not None:
            rel_posix = line.replace("\\", "/")
            git_added[rel_posix] = current_ts
    return git_added


def _parse_created_meta(value: Any) -> float | None:
    """Parse optional frontmatter 'created' value into a Unix timestamp."""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.timestamp()
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day).timestamp()
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                d = datetime.date.fromisoformat(text)
            except ValueError:
                return None
            dt = datetime.datetime(d.year, d.month, d.day)
        return dt.timestamp()
    return None


def _fs_created_ts(path: Path) -> float:
    """Best-effort filesystem creation timestamp for tie-breaking and uncommitted files."""
    st = path.stat()
    birth = getattr(st, "st_birthtime", None)
    if birth is not None:
        return float(birth)
    if os.name == "nt":
        return float(st.st_ctime)
    return float(st.st_mtime)


def _split_frontmatter(raw: str, path: Path) -> tuple[dict[str, Any], str]:
    text = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: отсутствует YAML frontmatter в начале файла")
    end_idx = text.find("\n---\n", 4)
    if end_idx == -1:
        if text.endswith("\n---"):
            end_idx = len(text) - 4
            body = ""
        else:
            raise ValueError(f"{path}: не найден закрывающий разделитель '---' frontmatter")
    else:
        body = text[end_idx + 5 :]
    meta_raw = text[4:end_idx]
    data = yaml.safe_load(meta_raw) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: frontmatter должен быть словарём YAML")
    return data, body.strip()


def load_wiki_site(root_dir: Path, strict: bool = False) -> WikiSite:
    """Load site.yaml and all content/**/*.md files, resolving links and backlinks."""
    site_yaml_path = root_dir / "site.yaml"
    with site_yaml_path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    sections_list = config.get("sections", [])
    sections_by_id = {sec["id"]: sec for sec in sections_list}
    valid_spoiler_levels = set(config.get("spoiler_levels", {}).keys()) or {
        "base",
        "route",
        "meta",
    }

    content_dir = root_dir / "content"
    md_files = sorted(content_dir.rglob("*.md")) if content_dir.exists() else []
    git_added = _load_git_added_timestamps(root_dir)

    pages: list[Page] = []
    pages_by_slug: dict[str, Page] = {}
    lookup_index: dict[str, str] = {}
    warnings: list[str] = []

    for md_path in md_files:
        raw = md_path.read_text(encoding="utf-8")
        meta, body_md = _split_frontmatter(raw, md_path)

        title = str(meta.get("title", "")).strip()
        section = str(meta.get("section", "")).strip()
        if not title:
            raise ValueError(f"{md_path}: отсутствует обязательное поле 'title'")
        if not section or section not in sections_by_id:
            raise ValueError(
                f"{md_path}: некорректное поле 'section' ({section!r}); "
                f"допустимы: {list(sections_by_id)}"
            )

        slug = str(meta.get("slug") or md_path.stem).strip()
        if not re.match(r"^[a-z0-9][a-z0-9_-]*$", slug):
            raise ValueError(f"{md_path}: slug {slug!r} должен быть в ASCII kebab-case")
        if slug in pages_by_slug:
            raise ValueError(
                f"{md_path}: дубликат slug {slug!r} (уже используется в {pages_by_slug[slug].source_path})"
            )

        page_type = str(meta.get("type", "lore")).strip()
        spoiler_level = str(meta.get("spoiler_level", "base")).strip()
        if spoiler_level not in valid_spoiler_levels:
            warnings.append(f"{md_path}: неизвестный spoiler_level {spoiler_level!r}")
            spoiler_level = "base"

        status = str(meta.get("status", "ready")).strip()
        summary = str(meta.get("summary", "")).strip()
        aliases = [str(a).strip() for a in (meta.get("aliases") or []) if str(a).strip()]
        categories = [
            str(c).strip() for c in (meta.get("categories") or []) if str(c).strip()
        ]
        navbox_ids = [
            str(nb).strip() for nb in (meta.get("navboxes") or []) if str(nb).strip()
        ]
        quote = meta.get("quote") if isinstance(meta.get("quote"), dict) else None
        infobox = meta.get("infobox") if isinstance(meta.get("infobox"), dict) else None

        plain_words = len(strip_markdown_plain(body_md).split())
        reading_minutes = max(1, math.ceil(plain_words / 180))

        rel_posix = md_path.relative_to(root_dir).as_posix()
        fs_ts = _fs_created_ts(md_path)
        explicit_ts = _parse_created_meta(meta.get("created"))
        if explicit_ts is not None:
            created_sort_key = (explicit_ts, explicit_ts)
        elif rel_posix in git_added:
            created_sort_key = (git_added[rel_posix], fs_ts)
        else:
            created_sort_key = (fs_ts, fs_ts)

        page = Page(
            slug=slug,
            title=title,
            section=section,
            page_type=page_type,
            spoiler_level=spoiler_level,
            status=status,
            summary=summary,
            aliases=aliases,
            categories=categories,
            navbox_ids=navbox_ids,
            quote=quote,
            infobox=infobox,
            body_md=body_md,
            source_path=md_path,
            reading_minutes=reading_minutes,
            created_sort_key=created_sort_key,
        )
        pages.append(page)
        pages_by_slug[slug] = page

        lookup_index[slug.lower()] = slug
        lookup_index[title.lower()] = slug
        for alias in aliases:
            lookup_index[alias.lower()] = slug

    def resolver(target: str) -> LinkResolution | None:
        key = target.strip().lower()
        found_slug = lookup_index.get(key)
        if not found_slug:
            return None
        target_page = pages_by_slug[found_slug]
        return LinkResolution(exists=True, slug=found_slug, title=target_page.title)

    parser = WikiMarkdownParser()

    for page in pages:
        (
            body_html,
            toc,
            outgoing_slugs,
            missing_targets,
            footnotes_html,
            parse_warnings,
        ) = parser.parse_document(page.body_md, resolver=resolver, root_prefix="../")

        page.body_html = body_html
        page.toc = toc
        page.footnotes_html = footnotes_html
        page.warnings.extend(parse_warnings)

        # Parse inline links inside summary, quote, and infobox with the same page context
        inline_ctx = ParseContext(resolver=resolver, root_prefix="../", record_links=True)
        inline_ctx.referenced_slugs = list(outgoing_slugs)
        inline_ctx.missing_targets = list(missing_targets)

        if page.summary:
            page.rendered_summary_html = parser.render_inline(page.summary, inline_ctx)

        if page.quote:
            q_text = str(page.quote.get("text", "")).strip()
            q_author = str(page.quote.get("author", "")).strip()
            q_source = str(page.quote.get("source", "")).strip()
            page.rendered_quote = {
                "text_html": parser.render_inline(q_text, inline_ctx),
                "author": q_author,
                "source_html": parser.render_inline(q_source, inline_ctx) if q_source else "",
            }

        if page.infobox:
            rendered_groups: list[dict[str, Any]] = []
            for grp in page.infobox.get("groups") or []:
                rendered_rows: list[dict[str, str]] = []
                for row in grp.get("rows") or []:
                    rendered_rows.append(
                        {
                            "label": str(row.get("label", "")).strip(),
                            "value_html": parser.render_inline(
                                str(row.get("value", "")).strip(), inline_ctx
                            ),
                        }
                    )
                rendered_groups.append(
                    {"title": str(grp.get("title", "")).strip(), "rows": rendered_rows}
                )

            rendered_images: list[dict[str, str]] = []
            for img in page.infobox.get("images") or []:
                if isinstance(img, dict) and img.get("src"):
                    src = str(img["src"]).strip()
                    if not re.match(r"^(?:https?://|data:)", src, re.IGNORECASE):
                        src = f"../{src.lstrip('./')}"
                    rendered_images.append(
                        {
                            "tab": str(img.get("tab", "Вид")).strip(),
                            "src": src,
                            "caption": str(img.get("caption", "")).strip(),
                        }
                    )

            single_src = str(page.infobox.get("image", "") or "").strip()
            if single_src and not re.match(r"^(?:https?://|data:)", single_src, re.IGNORECASE):
                single_src = f"../{single_src.lstrip('./')}"

            page.rendered_infobox = {
                "title": str(page.infobox.get("title") or page.title),
                "subtitle": str(page.infobox.get("subtitle", "")).strip(),
                "monogram": str(page.infobox.get("monogram") or page.title[0]).strip(),
                "image": single_src,
                "caption": str(page.infobox.get("caption", "")).strip(),
                "images": rendered_images,
                "groups": rendered_groups,
            }

        page.outgoing_slugs = [s for s in inline_ctx.referenced_slugs if s != page.slug]
        page.missing_targets = inline_ctx.missing_targets
        warnings.extend(f"{page.slug}: {w}" for w in page.warnings)

    # Compute backlinks
    for page in pages:
        for target_slug in page.outgoing_slugs:
            target = pages_by_slug.get(target_slug)
            if target and page not in target.backlinks:
                target.backlinks.append(page)
    for page in pages:
        page.backlinks.sort(key=lambda p: p.title.lower())

    # Group by sections & categories
    pages_by_section: dict[str, list[Page]] = {sec["id"]: [] for sec in sections_list}
    for page in sorted(pages, key=lambda p: p.title.lower()):
        pages_by_section[page.section].append(page)

    categories: dict[str, CategoryInfo] = {}
    for page in pages:
        for cat_name in page.categories:
            cat_slug = slugify_ru(cat_name)
            if cat_slug not in categories:
                categories[cat_slug] = CategoryInfo(name=cat_name, slug=cat_slug)
            categories[cat_slug].pages.append(page)
    for cat in categories.values():
        cat.pages.sort(key=lambda p: p.title.lower())

    # Collect missing links (redlinks)
    missing_links: dict[str, list[Page]] = {}
    for page in pages:
        for target in page.missing_targets:
            missing_links.setdefault(target, []).append(page)
    for target_pages in missing_links.values():
        target_pages.sort(key=lambda p: p.title.lower())

    if strict and warnings:
        raise ValueError("Ошибки/предупреждения разметки:\n  - " + "\n  - ".join(warnings))

    return WikiSite(
        config=config,
        pages=sorted(pages, key=lambda p: p.title.lower()),
        pages_by_slug=pages_by_slug,
        sections_by_id=sections_by_id,
        pages_by_section=pages_by_section,
        categories=dict(sorted(categories.items(), key=lambda kv: kv[1].name.lower())),
        missing_links=dict(sorted(missing_links.items(), key=lambda kv: kv[0].lower())),
        warnings=warnings,
    )
