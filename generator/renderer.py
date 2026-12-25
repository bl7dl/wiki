"""Render loaded WikiSite into static HTML + search-index.js inside docs/."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .loader import Page, WikiSite
from .markdown_wiki import slugify_ru, strip_markdown_plain


def _resolve_navboxes(
    site: WikiSite, navbox_ids: list[str], current_slug: str, root_prefix: str
) -> list[dict[str, Any]]:
    configured = site.config.get("navboxes", {})
    result: list[dict[str, Any]] = []
    for nb_id in navbox_ids:
        raw_nb = configured.get(nb_id)
        if not raw_nb:
            continue
        groups: list[dict[str, Any]] = []
        for grp in raw_nb.get("groups", []):
            items: list[dict[str, Any]] = []
            for item in grp.get("items", []):
                slug = str(item.get("slug", "")).strip()
                text = str(item.get("text", slug)).strip()
                target_page = site.pages_by_slug.get(slug)
                items.append(
                    {
                        "slug": slug,
                        "text": text,
                        "exists": target_page is not None,
                        "is_current": slug == current_slug,
                        "href": f"{root_prefix}wiki/{slug}.html" if target_page else "",
                    }
                )
            groups.append({"label": grp.get("label", ""), "items": items})
        result.append(
            {
                "id": nb_id,
                "title": raw_nb.get("title", nb_id),
                "groups": groups,
            }
        )
    return result


def _build_nav_tree(site: WikiSite, root_prefix: str) -> list[dict[str, Any]]:
    nav_tree: list[dict[str, Any]] = []
    for entry in site.config.get("nav", []):
        sec_id = entry.get("section", "")
        items: list[dict[str, Any]] = []
        for item in entry.get("items", []):
            slug = str(item.get("slug", "")).strip()
            text = str(item.get("text", slug)).strip()
            exists = slug in site.pages_by_slug
            items.append(
                {
                    "slug": slug,
                    "text": text,
                    "exists": exists,
                    "href": f"{root_prefix}wiki/{slug}.html" if exists else "",
                }
            )
        nav_tree.append(
            {
                "label": entry.get("label", ""),
                "section": sec_id,
                "items": items,
            }
        )
    return nav_tree


def _group_alphabetically(pages: list[Page]) -> list[tuple[str, list[Page]]]:
    buckets: dict[str, list[Page]] = {}
    for page in pages:
        first = page.title.lstrip("«\"' ").upper()[:1] or "#"
        buckets.setdefault(first, []).append(page)
    return sorted(buckets.items(), key=lambda kv: kv[0])


def render_wiki_site(site: WikiSite, root_dir: Path) -> None:
    """Write the complete static website to root_dir/docs."""
    docs_dir = root_dir / "docs"
    if docs_dir.exists():
        shutil.rmtree(docs_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "wiki").mkdir(parents=True, exist_ok=True)
    (docs_dir / "category").mkdir(parents=True, exist_ok=True)
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")

    static_src = root_dir / "static"
    assets_dst = docs_dir / "assets"
    if static_src.exists():
        shutil.copytree(static_src, assets_dst)
    else:
        assets_dst.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(root_dir / "templates")),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals["slugify_ru"] = slugify_ru

    base_stats = {
        "article_count": len(site.pages),
        "category_count": len(site.categories),
        "section_count": len(site.config.get("sections", [])),
        "missing_count": len(site.missing_links),
    }

    def common_ctx(root_prefix: str, active_section: str = "") -> dict[str, Any]:
        return {
            "site": site.config,
            "stats": base_stats,
            "root_prefix": root_prefix,
            "active_section": active_section,
            "nav_tree": _build_nav_tree(site, root_prefix),
            "sections": site.config.get("sections", []),
            "pages_by_section": site.pages_by_section,
            "spoiler_levels": site.config.get("spoiler_levels", {}),
            "type_labels": site.config.get("type_labels", {}),
            "top_categories": list(site.categories.values())[:10],
        }

    # 1. Home page (docs/index.html)
    recent_pages = sorted(
        site.pages,
        key=lambda p: (-p.created_sort_key[0], -p.created_sort_key[1], p.title.lower()),
    )
    home_tpl = env.get_template("home.html")
    home_html = home_tpl.render(
        **common_ctx(root_prefix="", active_section="home"),
        page_title=site.config.get("title", "Вики"),
        recent_pages=recent_pages,
    )
    (docs_dir / "index.html").write_text(home_html, encoding="utf-8")

    # 2. All pages & maintenance index (docs/all-pages.html)
    all_tpl = env.get_template("all_pages.html")
    all_html = all_tpl.render(
        **common_ctx(root_prefix="", active_section="all"),
        page_title=f"Все статьи — {site.config.get('title', 'Вики')}",
        alphabet_groups=_group_alphabetically(site.pages),
        all_categories=list(site.categories.values()),
        missing_links=site.missing_links,
    )
    (docs_dir / "all-pages.html").write_text(all_html, encoding="utf-8")

    # 3. 404 page (docs/404.html)
    notfound_tpl = env.get_template("404.html")
    notfound_html = notfound_tpl.render(
        **common_ctx(root_prefix="", active_section=""),
        page_title=f"Страница не найдена — {site.config.get('title', 'Вики')}",
    )
    (docs_dir / "404.html").write_text(notfound_html, encoding="utf-8")

    # 4. Article pages (docs/wiki/<slug>.html)
    article_tpl = env.get_template("article.html")
    for page in site.pages:
        sec_info = site.sections_by_id.get(page.section, {})
        cat_objs = [
            {"name": name, "slug": slugify_ru(name)} for name in page.categories
        ]
        navboxes = _resolve_navboxes(site, page.navbox_ids, page.slug, root_prefix="../")
        article_html = article_tpl.render(
            **common_ctx(root_prefix="../", active_section=page.section),
            page_title=f"{page.title} — {site.config.get('title', 'Вики')}",
            page=page,
            section_info=sec_info,
            page_categories=cat_objs,
            navboxes=navboxes,
            toc_items=page.toc if len(page.toc) >= 2 else [],
        )
        (docs_dir / "wiki" / f"{page.slug}.html").write_text(
            article_html, encoding="utf-8"
        )

    # 5. Category pages (docs/category/<cat_slug>.html)
    cat_tpl = env.get_template("category.html")
    for cat in site.categories.values():
        cat_html = cat_tpl.render(
            **common_ctx(root_prefix="../", active_section=""),
            page_title=f"Категория: {cat.name} — {site.config.get('title', 'Вики')}",
            category=cat,
        )
        (docs_dir / "category" / f"{cat.slug}.html").write_text(
            cat_html, encoding="utf-8"
        )

    # 6. Search + Hover Preview index (docs/assets/search-index.js)
    search_items: list[dict[str, Any]] = []
    for page in site.pages:
        sec_info = site.sections_by_id.get(page.section, {})
        spoiler_info = site.config.get("spoiler_levels", {}).get(page.spoiler_level, {})
        plain_body = strip_markdown_plain(page.body_md)
        excerpt = plain_body[:240].rstrip() + ("…" if len(plain_body) > 240 else "")
        search_items.append(
            {
                "slug": page.slug,
                "title": page.title,
                "section": page.section,
                "section_name": sec_info.get("name", page.section),
                "type": page.page_type,
                "type_label": site.config.get("type_labels", {}).get(
                    page.page_type, page.page_type
                ),
                "spoiler_level": page.spoiler_level,
                "spoiler_badge": spoiler_info.get("badge", page.spoiler_level),
                "summary": page.summary or excerpt,
                "aliases": page.aliases,
                "categories": page.categories,
                "headings": [t.text for t in page.toc],
                "excerpt": excerpt,
            }
        )

    search_js = (
        "window.WIKI_SEARCH_INDEX = "
        + json.dumps(search_items, ensure_ascii=False, indent=2)
        + ";\n"
    )
    (assets_dst / "search-index.js").write_text(search_js, encoding="utf-8")
