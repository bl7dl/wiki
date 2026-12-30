"""Custom Markdown + Fandom Wiki syntax parser (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass
import html
import re
from typing import Callable

_TRANSLIT_MAP = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}

_SPOILER_BADGES = {
    "base": ("🟢", "Общий слой"),
    "route": ("🟡", "Спойлеры рута"),
    "meta": ("🔴", "Глубокий лор"),
}

_CALLOUT_TITLES = {
    "info": "Примечание",
    "warning": "Предупреждение",
    "lore": "Лор и трактовки",
}


def slugify_ru(text: str) -> str:
    """Transliterate Russian/Unicode text into a clean ASCII kebab-case slug."""
    cleaned = re.sub(r"<[^>]+>", "", text)
    cleaned = re.sub(r"[`*_~\[\]]", "", cleaned)
    out: list[str] = []
    for ch in cleaned.lower():
        if ch in _TRANSLIT_MAP:
            out.append(_TRANSLIT_MAP[ch])
        elif ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-{2,}", "-", "".join(out)).strip("-")
    return slug or "section"


def strip_markdown_plain(text: str) -> str:
    """Convert light Markdown/wikilinks into plain text for search excerpts."""
    text = re.sub(r"\[\[([^\]|#]+)(?:#[^\]|]+)?\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]|#]+)(?:#[^\]]+)?\]\]", r"\1", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[\^[^\]]+\]", "", text)
    text = re.sub(r":::[a-z]+[^\n]*", "", text)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[`*_~#>]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_attrs(raw: str) -> dict[str, str]:
    """Parse key=value and key=\"value with spaces\" attributes."""
    attrs: dict[str, str] = {}
    pattern = re.compile(r'([a-zA-Z_][a-zA-Z0-9_-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))')
    for match in pattern.finditer(raw):
        key = match.group(1).lower()
        val = match.group(2) if match.group(2) is not None else (
            match.group(3) if match.group(3) is not None else (match.group(4) or "")
        )
        attrs[key] = val
    return attrs


@dataclass
class TocItem:
    level: int
    text: str
    anchor: str


@dataclass
class LinkResolution:
    exists: bool
    slug: str
    title: str


ResolverFn = Callable[[str], LinkResolution | None]


class ParseContext:
    """Mutable per-document state shared across nested blocks."""

    def __init__(
        self,
        resolver: ResolverFn | None = None,
        root_prefix: str = "",
        record_links: bool = True,
    ) -> None:
        self.resolver = resolver
        self.root_prefix = root_prefix
        self.record_links = record_links
        self.toc: list[TocItem] = []
        self.used_anchors: dict[str, int] = {}
        self.referenced_slugs: list[str] = []
        self.missing_targets: list[str] = []
        self.footnote_defs: dict[str, str] = {}
        self.footnote_order: list[str] = []
        self.tab_counter = 0
        self.spoiler_counter = 0
        self.warnings: list[str] = []

    def unique_anchor(self, base: str) -> str:
        count = self.used_anchors.get(base, 0) + 1
        self.used_anchors[base] = count
        if count == 1:
            return base
        return f"{base}-{count}"

    def register_footnote(self, fn_id: str) -> int:
        if fn_id not in self.footnote_order:
            self.footnote_order.append(fn_id)
        return self.footnote_order.index(fn_id) + 1

    def record_resolved(self, slug: str) -> None:
        if self.record_links and slug not in self.referenced_slugs:
            self.referenced_slugs.append(slug)

    def record_missing(self, target: str) -> None:
        if self.record_links and target not in self.missing_targets:
            self.missing_targets.append(target)


class WikiMarkdownParser:
    """Recursive parser supporting standard Markdown plus Fandom-style wiki blocks."""

    def parse_document(
        self,
        source: str,
        resolver: ResolverFn | None = None,
        root_prefix: str = "",
    ) -> tuple[str, list[TocItem], list[str], list[str], str, list[str]]:
        """Parse full Markdown body and return HTML, TOC, links, missing links, footnotes HTML, warnings."""
        ctx = ParseContext(resolver=resolver, root_prefix=root_prefix, record_links=True)
        normalized = source.replace("\r\n", "\n").replace("\r", "\n")
        cleaned = self._extract_footnotes(normalized, ctx)
        body_html = self._parse_blocks(cleaned.split("\n"), ctx, collect_toc=True)
        footnotes_html = self._render_footnotes(ctx)
        return (
            body_html,
            ctx.toc,
            ctx.referenced_slugs,
            ctx.missing_targets,
            footnotes_html,
            ctx.warnings,
        )

    def render_inline(
        self,
        text: str,
        ctx: ParseContext,
        allow_links: bool = True,
    ) -> str:
        """Render inline Markdown, wikilinks, code spans, emphasis, and footnotes."""
        if not text:
            return ""

        placeholders: list[str] = []

        def hold(snippet: str) -> str:
            token = f"\x00PH{len(placeholders)}X\x00"
            placeholders.append(snippet)
            return token

        # 1. Mask inline code spans first so brackets/underscores inside code stay literal.
        def _code_repl(match: re.Match[str]) -> str:
            return hold(f"<code>{html.escape(match.group(1), quote=False)}</code>")

        working = re.sub(r"`([^`\n]+)`", _code_repl, text)

        # 1b. Allow safe inline line breaks (<br>, <br/>) inside table cells and prose.
        working = re.sub(
            r"<br\s*/?>", lambda _: hold("<br>"), working, flags=re.IGNORECASE
        )

        # 2. Escape remaining raw HTML characters.
        working = html.escape(working, quote=False)

        if allow_links:
            # 3. Images ![alt](src)
            def _img_repl(match: re.Match[str]) -> str:
                alt = match.group(1)
                src = match.group(2).strip()
                if not re.match(r"^(?:https?://|data:|#)", src, re.IGNORECASE):
                    src = f"{ctx.root_prefix}{src.lstrip('./')}"
                return hold(
                    f'<img class="wiki-inline-img" src="{html.escape(src, quote=True)}" '
                    f'alt="{html.escape(alt, quote=True)}" loading="lazy">'
                )

            working = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", _img_repl, working)

            # 4. Wikilinks [[target#anchor|label]]
            def _wikilink_repl(match: re.Match[str]) -> str:
                raw_target = html.unescape(match.group(1)).strip()
                raw_label = match.group(2)

                target_part, anchor_part = (
                    raw_target.split("#", 1) if "#" in raw_target else (raw_target, "")
                )
                target_part = target_part.strip()
                anchor_part = anchor_part.strip()

                label_text = (
                    html.unescape(raw_label).strip()
                    if raw_label is not None
                    else (target_part or anchor_part)
                )
                label_html = self._format_emphasis(html.escape(label_text, quote=False))

                # Pure same-page anchor link [[#heading|Text]]
                if not target_part and anchor_part:
                    anchor_slug = slugify_ru(anchor_part)
                    return hold(f'<a href="#{anchor_slug}">{label_html}</a>')

                resolved = ctx.resolver(target_part) if ctx.resolver else None
                if resolved and resolved.exists:
                    ctx.record_resolved(resolved.slug)
                    href = f"{ctx.root_prefix}wiki/{resolved.slug}.html"
                    if anchor_part:
                        href += f"#{slugify_ru(anchor_part)}"
                    return hold(
                        f'<a class="wikilink" href="{html.escape(href, quote=True)}" '
                        f'data-preview-slug="{html.escape(resolved.slug, quote=True)}">'
                        f"{label_html}</a>"
                    )

                ctx.record_missing(target_part)
                title_attr = html.escape(
                    f"Статья «{target_part}» ещё не создана", quote=True
                )
                return hold(
                    f'<span class="redlink" title="{title_attr}">{label_html}</span>'
                )

            working = re.sub(r"\[\[([^\]|]+?)(?:\|([^\]]+?))?\]\]", _wikilink_repl, working)

            # 5. Standard Markdown links [label](url)
            def _mdlink_repl(match: re.Match[str]) -> str:
                raw_label = match.group(1)
                raw_url = html.unescape(match.group(2)).strip()
                label_html = self._format_emphasis(raw_label)
                if re.match(r"^https?://", raw_url, re.IGNORECASE):
                    return hold(
                        f'<a class="external-link" href="{html.escape(raw_url, quote=True)}" '
                        f'target="_blank" rel="noopener noreferrer">{label_html}</a>'
                    )
                if raw_url.startswith("#") or raw_url.startswith("mailto:"):
                    return hold(
                        f'<a href="{html.escape(raw_url, quote=True)}">{label_html}</a>'
                    )
                rel_url = f"{ctx.root_prefix}{raw_url.lstrip('./')}"
                return hold(
                    f'<a href="{html.escape(rel_url, quote=True)}">{label_html}</a>'
                )

            working = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _mdlink_repl, working)

            # 6. Footnote references [^id]
            def _fn_repl(match: re.Match[str]) -> str:
                fn_id = match.group(1).strip()
                if fn_id not in ctx.footnote_defs:
                    ctx.warnings.append(f"Упомянута неопределённая сноска [^{fn_id}]")
                    return match.group(0)
                num = ctx.register_footnote(fn_id)
                return hold(
                    f'<sup class="footnote-ref" id="fnref-{num}">'
                    f'<a href="#fn-{num}" title="Примечание {num}">[{num}]</a></sup>'
                )

            working = re.sub(r"\[\^([^\]]+)\]", _fn_repl, working)

        # 7. Formatting (bold, italic, strikethrough)
        working = self._format_emphasis(working)

        # 8. Restore masked placeholders (run iteratively in case a placeholder sat inside another)
        for _ in range(3):
            if "\x00PH" not in working:
                break
            working = re.sub(
                r"\x00PH(\d+)X\x00",
                lambda m: placeholders[int(m.group(1))],
                working,
            )
        return working

    def _format_emphasis(self, text: str) -> str:
        text = re.sub(r"\*\*\*([^\n*]+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
        text = re.sub(r"\*\*([^\n*]+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"__([^\n_]+?)__", r"<strong>\1</strong>", text)
        text = re.sub(r"\*([^\n*]+?)\*", r"<em>\1</em>", text)
        text = re.sub(r"(^|[\s(>])_([^_\n]+?)_([\s).,!?:;<]|$)", r"\1<em>\2</em>\3", text)
        text = re.sub(r"~~([^\n~]+?)~~", r"<del>\1</del>", text)
        return text

    def _extract_footnotes(self, source: str, ctx: ParseContext) -> str:
        """Pull out [^id]: definitions outside fenced code blocks."""
        lines = source.split("\n")
        kept: list[str] = []
        in_fence = False
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("```"):
                in_fence = not in_fence
                kept.append(line)
                i += 1
                continue
            if not in_fence:
                m = re.match(r"^\[\^([^\]]+)\]:\s*(.*)$", line)
                if m:
                    fn_id = m.group(1).strip()
                    parts = [m.group(2).strip()]
                    i += 1
                    while i < len(lines) and (
                        lines[i].startswith("    ") or lines[i].startswith("\t")
                    ):
                        parts.append(lines[i].strip())
                        i += 1
                    ctx.footnote_defs[fn_id] = " ".join(p for p in parts if p)
                    continue
            kept.append(line)
            i += 1
        return "\n".join(kept)

    def _render_footnotes(self, ctx: ParseContext) -> str:
        if not ctx.footnote_order:
            return ""
        items_html: list[str] = []
        for idx, fn_id in enumerate(ctx.footnote_order, start=1):
            raw = ctx.footnote_defs.get(fn_id, "")
            rendered = self.render_inline(raw, ctx, allow_links=True)
            items_html.append(
                f'<li id="fn-{idx}">{rendered} '
                f'<a class="footnote-backref" href="#fnref-{idx}" title="Назад к тексту">↩</a></li>'
            )
        return "<ol class=\"footnotes-list\">" + "".join(items_html) + "</ol>"

    def _parse_blocks(
        self, lines: list[str], ctx: ParseContext, collect_toc: bool = True
    ) -> str:
        out: list[str] = []
        i = 0
        n = len(lines)

        while i < n:
            line = lines[i]
            stripped = line.strip()

            if not stripped:
                i += 1
                continue

            # 1. Fenced code block
            if stripped.startswith("```"):
                lang = stripped[3:].strip()
                i += 1
                code_lines: list[str] = []
                while i < n and not lines[i].strip().startswith("```"):
                    code_lines.append(lines[i])
                    i += 1
                if i < n:
                    i += 1
                else:
                    ctx.warnings.append("Незакрытый блок кода ```")
                lang_attr = f' class="language-{html.escape(lang, quote=True)}"' if lang else ""
                code_body = html.escape("\n".join(code_lines), quote=False)
                out.append(f"<pre><code{lang_attr}>{code_body}</code></pre>")
                continue

            # 2. Custom container: :::tabs
            if stripped == ":::tabs":
                inner, next_i, closed = self._collect_container(
                    lines, i + 1, ":::tabs", ":::endtabs"
                )
                if not closed:
                    ctx.warnings.append("Незакрытый контейнер :::tabs")
                out.append(self._render_tabs(inner, ctx, collect_toc=collect_toc))
                i = next_i
                continue

            # 3. Custom container: :::spoiler
            if stripped.startswith(":::spoiler"):
                attrs = _parse_attrs(stripped[len(":::spoiler") :].strip())
                inner, next_i, closed = self._collect_container(
                    lines, i + 1, ":::spoiler", ":::endspoiler"
                )
                if not closed:
                    ctx.warnings.append("Незакрытый контейнер :::spoiler")
                out.append(self._render_spoiler(attrs, inner, ctx))
                i = next_i
                continue

            # 4. Custom container: :::quote
            if stripped.startswith(":::quote"):
                attrs = _parse_attrs(stripped[len(":::quote") :].strip())
                inner, next_i, closed = self._collect_container(
                    lines, i + 1, ":::quote", ":::endquote"
                )
                if not closed:
                    ctx.warnings.append("Незакрытый контейнер :::quote")
                out.append(self._render_quote(attrs, inner, ctx))
                i = next_i
                continue

            # 5. Custom container: :::callout
            if stripped.startswith(":::callout"):
                attrs = _parse_attrs(stripped[len(":::callout") :].strip())
                inner, next_i, closed = self._collect_container(
                    lines, i + 1, ":::callout", ":::endcallout"
                )
                if not closed:
                    ctx.warnings.append("Незакрытый контейнер :::callout")
                out.append(self._render_callout(attrs, inner, ctx))
                i = next_i
                continue

            # 5b. Custom directive: :::figure src="..." caption="..." align="right|center|wide"
            if stripped.startswith(":::figure"):
                attrs = _parse_attrs(stripped[len(":::figure") :].strip())
                out.append(self._render_figure(attrs, ctx))
                i += 1
                continue

            # 5c. Custom container: :::gallery ... :::endgallery
            if stripped.startswith(":::gallery"):
                inner, next_i, closed = self._collect_container(
                    lines, i + 1, ":::gallery", ":::endgallery"
                )
                if not closed:
                    ctx.warnings.append("Незакрытый контейнер :::gallery")
                out.append(self._render_gallery(inner, ctx))
                i = next_i
                continue

            # 6. Horizontal rule
            if re.match(r"^(?:-{3,}|\*{3,}|_{3,})$", stripped):
                out.append("<hr>")
                i += 1
                continue

            # 7. Headings (# .. ####)
            h_match = re.match(r"^(#{1,4})\s+(.+?)\s*#*$", stripped)
            if h_match:
                level = len(h_match.group(1))
                raw_text = h_match.group(2).strip()
                plain_text = strip_markdown_plain(raw_text)
                anchor = ctx.unique_anchor(slugify_ru(plain_text))
                rendered_text = self.render_inline(raw_text, ctx)
                if collect_toc and level in (2, 3):
                    ctx.toc.append(TocItem(level=level, text=plain_text, anchor=anchor))
                out.append(
                    f'<h{level} id="{anchor}">{rendered_text}'
                    f'<a class="heading-anchor" href="#{anchor}" aria-label="Ссылка на раздел">¶</a>'
                    f"</h{level}>"
                )
                i += 1
                continue

            # 8. Pipe tables
            if "|" in stripped and i + 1 < n and self._is_table_sep(lines[i + 1].strip()):
                table_html, next_i = self._parse_table(lines, i, ctx)
                out.append(table_html)
                i = next_i
                continue

            # 9. Blockquote (> ...)
            if stripped.startswith(">"):
                quote_lines: list[str] = []
                while i < n and lines[i].strip().startswith(">"):
                    quote_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                inner_html = self._parse_blocks(quote_lines, ctx, collect_toc=False)
                out.append(f'<blockquote class="wiki-blockquote">{inner_html}</blockquote>')
                continue

            # 10. Unordered / Ordered lists
            list_match = self._match_list_line(line)
            if list_match:
                list_html, next_i = self._parse_list(lines, i, ctx)
                out.append(list_html)
                i = next_i
                continue

            # 11. Paragraph
            para_lines: list[str] = []
            while i < n:
                cur = lines[i]
                cur_s = cur.strip()
                if not cur_s:
                    break
                if (
                    cur_s.startswith("```")
                    or cur_s.startswith(":::")
                    or re.match(r"^#{1,4}\s+", cur_s)
                    or re.match(r"^(?:-{3,}|\*{3,}|_{3,})$", cur_s)
                    or cur_s.startswith(">")
                    or self._match_list_line(cur) is not None
                    or ("|" in cur_s and i + 1 < n and self._is_table_sep(lines[i + 1].strip()))
                ):
                    break
                para_lines.append(cur_s)
                i += 1
            if para_lines:
                joined = " ".join(para_lines)
                out.append(f"<p>{self.render_inline(joined, ctx)}</p>")
            else:
                # Fallback to avoid infinite loop on malformed directives
                out.append(f"<p>{self.render_inline(stripped, ctx)}</p>")
                i += 1

        return "\n".join(out)

    def _collect_container(
        self, lines: list[str], start: int, open_prefix: str, close_tag: str
    ) -> tuple[list[str], int, bool]:
        depth = 1
        in_fence = False
        collected: list[str] = []
        i = start
        while i < len(lines):
            s = lines[i].strip()
            if s.startswith("```"):
                in_fence = not in_fence
            elif not in_fence:
                if s.startswith(open_prefix):
                    depth += 1
                elif s == close_tag:
                    depth -= 1
                    if depth == 0:
                        return collected, i + 1, True
            collected.append(lines[i])
            i += 1
        return collected, i, False

    def _render_tabs(
        self, inner_lines: list[str], ctx: ParseContext, collect_toc: bool
    ) -> str:
        ctx.tab_counter += 1
        tabs_id = f"tabs-{ctx.tab_counter}"
        tabs: list[tuple[str, list[str]]] = []
        current_title: str | None = None
        current_buf: list[str] = []
        nested_tabs_depth = 0
        in_fence = False

        for line in inner_lines:
            s = line.strip()
            if s.startswith("```"):
                in_fence = not in_fence
            if not in_fence:
                if s == ":::tabs":
                    nested_tabs_depth += 1
                elif s == ":::endtabs" and nested_tabs_depth > 0:
                    nested_tabs_depth -= 1
                elif nested_tabs_depth == 0 and s.startswith(":::tab "):
                    if current_title is not None:
                        tabs.append((current_title, current_buf))
                    current_title = s[len(":::tab ") :].strip()
                    current_buf = []
                    continue
            if current_title is not None:
                current_buf.append(line)

        if current_title is not None:
            tabs.append((current_title, current_buf))

        if not tabs:
            return self._parse_blocks(inner_lines, ctx, collect_toc=False)

        buttons: list[str] = []
        panels: list[str] = []
        for idx, (tab_title, buf) in enumerate(tabs):
            active_cls = " is-active" if idx == 0 else ""
            aria_sel = "true" if idx == 0 else "false"
            hidden_attr = "" if idx == 0 else " hidden"
            panel_id = f"{tabs_id}-panel-{idx}"
            btn_id = f"{tabs_id}-btn-{idx}"
            buttons.append(
                f'<button type="button" class="wiki-tab-btn{active_cls}" '
                f'id="{btn_id}" role="tab" aria-selected="{aria_sel}" '
                f'aria-controls="{panel_id}" data-tab-target="{panel_id}">'
                f"{html.escape(tab_title, quote=False)}</button>"
            )
            panel_body = self._parse_blocks(buf, ctx, collect_toc=False)
            panels.append(
                f'<div class="wiki-tab-panel{active_cls}" id="{panel_id}" '
                f'role="tabpanel" aria-labelledby="{btn_id}"{hidden_attr}>'
                f"{panel_body}</div>"
            )

        return (
            f'<div class="wiki-tabs" id="{tabs_id}">'
            f'<div class="wiki-tab-buttons" role="tablist">{"".join(buttons)}</div>'
            f'<div class="wiki-tab-panels">{"".join(panels)}</div>'
            f"</div>"
        )

    def _render_spoiler(
        self, attrs: dict[str, str], inner_lines: list[str], ctx: ParseContext
    ) -> str:
        ctx.spoiler_counter += 1
        level = attrs.get("level", "route").lower()
        if level not in _SPOILER_BADGES:
            level = "route"
        icon, level_label = _SPOILER_BADGES[level]
        title = attrs.get("title") or "Скрытый спойлер"
        body_id = f"spoiler-body-{ctx.spoiler_counter}"
        body_html = self._parse_blocks(inner_lines, ctx, collect_toc=False)
        return (
            f'<div class="wiki-spoiler spoiler-level-{level}" '
            f'data-spoiler-level="{level}" data-spoiler-open="false">'
            f'<button type="button" class="wiki-spoiler-toggle" '
            f'aria-expanded="false" aria-controls="{body_id}">'
            f'<span class="wiki-spoiler-badge">{icon} {html.escape(level_label, quote=False)}</span>'
            f'<span class="wiki-spoiler-title">{html.escape(title, quote=False)}</span>'
            f'<span class="wiki-spoiler-state">Показать</span>'
            f"</button>"
            f'<div class="wiki-spoiler-body" id="{body_id}" hidden>{body_html}</div>'
            f"</div>"
        )

    def _render_quote(
        self, attrs: dict[str, str], inner_lines: list[str], ctx: ParseContext
    ) -> str:
        text = " ".join(line.strip() for line in inner_lines if line.strip())
        rendered_text = self.render_inline(text, ctx)
        author = attrs.get("author", "").strip()
        source = attrs.get("source", "").strip()
        cite_parts: list[str] = []
        if author:
            cite_parts.append(f"<strong>{html.escape(author, quote=False)}</strong>")
        if source:
            cite_parts.append(self.render_inline(source, ctx))
        cite_html = (
            f'<figcaption class="wiki-quote-cite">— {", ".join(cite_parts)}</figcaption>'
            if cite_parts
            else ""
        )
        return (
            f'<figure class="wiki-quote">'
            f'<blockquote>«{rendered_text}»</blockquote>'
            f"{cite_html}</figure>"
        )

    def _render_callout(
        self, attrs: dict[str, str], inner_lines: list[str], ctx: ParseContext
    ) -> str:
        ctype = attrs.get("type", "info").lower()
        if ctype not in _CALLOUT_TITLES:
            ctype = "info"
        title = attrs.get("title") or _CALLOUT_TITLES[ctype]
        body_html = self._parse_blocks(inner_lines, ctx, collect_toc=False)
        return (
            f'<div class="wiki-callout callout-{ctype}">'
            f'<div class="wiki-callout-title">{html.escape(title, quote=False)}</div>'
            f'<div class="wiki-callout-body">{body_html}</div>'
            f"</div>"
        )

    @staticmethod
    def _resolve_media_src(raw_src: str, ctx: ParseContext) -> str:
        src = raw_src.strip()
        if not src:
            return ""
        if not re.match(r"^(?:https?://|data:|#)", src, re.IGNORECASE):
            src = f"{ctx.root_prefix}{src.lstrip('./')}"
        return src

    def _render_figure(self, attrs: dict[str, str], ctx: ParseContext) -> str:
        raw_src = attrs.get("src", "").strip()
        if not raw_src:
            ctx.warnings.append("Директива :::figure без атрибута src")
            return ""
        resolved_src = self._resolve_media_src(raw_src, ctx)
        align = attrs.get("align", "right").strip().lower()
        if align not in {"right", "center", "wide"}:
            align = "right"
        caption = attrs.get("caption", "").strip()
        alt = attrs.get("alt", "").strip() or strip_markdown_plain(caption) or "Иллюстрация"
        caption_html = (
            f"<figcaption>{self.render_inline(caption, ctx, allow_links=True)}</figcaption>"
            if caption
            else ""
        )
        return (
            f'<figure class="wiki-figure wiki-figure-{align}">'
            f'<img src="{html.escape(resolved_src, quote=True)}" '
            f'alt="{html.escape(alt, quote=True)}" loading="lazy">'
            f"{caption_html}</figure>"
        )

    def _render_gallery(self, inner_lines: list[str], ctx: ParseContext) -> str:
        items_html: list[str] = []
        for raw_line in inner_lines:
            line = raw_line.strip()
            if not line:
                continue
            if "|" in line:
                src_part, cap_part = line.split("|", 1)
            else:
                src_part, cap_part = line, ""
            resolved_src = self._resolve_media_src(src_part, ctx)
            if not resolved_src:
                continue
            caption = cap_part.strip()
            alt = strip_markdown_plain(caption) or "Иллюстрация"
            cap_html = (
                f"<figcaption>{self.render_inline(caption, ctx, allow_links=True)}</figcaption>"
                if caption
                else ""
            )
            items_html.append(
                f'<figure class="wiki-gallery-item">'
                f'<img src="{html.escape(resolved_src, quote=True)}" '
                f'alt="{html.escape(alt, quote=True)}" loading="lazy">'
                f"{cap_html}</figure>"
            )
        return f'<div class="wiki-gallery">{"".join(items_html)}</div>'

    @staticmethod
    def _is_table_sep(line: str) -> bool:
        if "|" not in line:
            return False
        cells = WikiMarkdownParser._split_table_row(line)
        return bool(cells) and all(
            re.match(r"^:?-{2,}:?$", c.strip()) for c in cells
        )

    @staticmethod
    def _split_table_row(line: str) -> list[str]:
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|"):
            s = s[:-1]
        cells: list[str] = []
        buf: list[str] = []
        in_code = False
        escaped = False
        bracket_depth = 0
        idx = 0
        while idx < len(s):
            ch = s[idx]
            if escaped:
                buf.append(ch)
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "`":
                in_code = not in_code
                buf.append(ch)
            elif not in_code and s[idx : idx + 2] == "[[":
                bracket_depth += 1
                buf.append("[[")
                idx += 2
                continue
            elif not in_code and bracket_depth > 0 and s[idx : idx + 2] == "]]":
                bracket_depth -= 1
                buf.append("]]")
                idx += 2
                continue
            elif ch == "|" and not in_code and bracket_depth == 0:
                cells.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
            idx += 1
        cells.append("".join(buf).strip())
        return cells

    def _parse_table(
        self, lines: list[str], start: int, ctx: ParseContext
    ) -> tuple[str, int]:
        headers = self._split_table_row(lines[start])
        seps = self._split_table_row(lines[start + 1])
        aligns: list[str] = []
        for sep in seps:
            s = sep.strip()
            if s.startswith(":") and s.endswith(":"):
                aligns.append("center")
            elif s.endswith(":"):
                aligns.append("right")
            else:
                aligns.append("left")

        i = start + 2
        rows: list[list[str]] = []
        while i < len(lines):
            cur = lines[i].strip()
            if not cur or "|" not in cur:
                break
            rows.append(self._split_table_row(cur))
            i += 1

        th_html = "".join(
            f'<th style="text-align:{aligns[idx] if idx < len(aligns) else "left"}">'
            f"{self.render_inline(cell, ctx)}</th>"
            for idx, cell in enumerate(headers)
        )
        tr_list: list[str] = []
        for row in rows:
            tds: list[str] = []
            for idx in range(len(headers)):
                val = row[idx] if idx < len(row) else ""
                al = aligns[idx] if idx < len(aligns) else "left"
                tds.append(f'<td style="text-align:{al}">{self.render_inline(val, ctx)}</td>')
            tr_list.append("<tr>" + "".join(tds) + "</tr>")

        table_html = (
            '<div class="table-wrap"><table class="wikitable">'
            f"<thead><tr>{th_html}</tr></thead>"
            f"<tbody>{''.join(tr_list)}</tbody>"
            "</table></div>"
        )
        return table_html, i

    @staticmethod
    def _match_list_line(line: str) -> tuple[int, str, str] | None:
        m_ul = re.match(r"^(\s*)[-*]\s+(.+)$", line)
        if m_ul:
            return len(m_ul.group(1)), "ul", m_ul.group(2)
        m_ol = re.match(r"^(\s*)\d+\.\s+(.+)$", line)
        if m_ol:
            return len(m_ol.group(1)), "ol", m_ol.group(2)
        return None

    def _parse_list(
        self, lines: list[str], start: int, ctx: ParseContext
    ) -> tuple[str, int]:
        first = self._match_list_line(lines[start])
        assert first is not None
        base_indent, list_tag, _ = first
        items: list[str] = []
        i = start

        while i < len(lines):
            m = self._match_list_line(lines[i])
            if not m:
                break
            indent, tag, content = m
            if indent < base_indent or (indent == base_indent and tag != list_tag):
                break
            if indent > base_indent:
                sub_html, i = self._parse_list(lines, i, ctx)
                if items:
                    items[-1] = items[-1][:-5] + sub_html + "</li>"
                continue
            item_html = self.render_inline(content.strip(), ctx)
            i += 1
            while i < len(lines):
                sub_m = self._match_list_line(lines[i])
                if sub_m and sub_m[0] > base_indent:
                    sub_html, i = self._parse_list(lines, i, ctx)
                    item_html += sub_html
                else:
                    break
            items.append(f"<li>{item_html}</li>")

        return f"<{list_tag}>{''.join(items)}</{list_tag}>", i
