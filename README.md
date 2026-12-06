# 7 Дней Лета: Lost Alpha Вики (7DL Lore Wiki)

Статическая энциклопедия лора, устройства мира, персонажей, рутов и истории визуальной новеллы **«7 Дней Лета: Lost Alpha»**, собранная собственным Python-генератором в оформлении в духе Fandom.com для публикации на `github.io`.

## Требования

- Python 3.10+ (проверено на Python 3.12)
- Установленные зависимости: `PyYAML`, `Jinja2`

При необходимости установите их:

```bash
pip install pyyaml jinja2
```

## Структура проекта

- `site.yaml` — глобальные настройки, 4 раздела (`world`, `characters`, `routes`, `history`), меню, уровни спойлеров и навбоксы.
- `content/` — исходные статьи в Markdown + YAML frontmatter (`world/`, `characters/`, `routes/`, `history/`).
- `archetypes/` — готовые шаблоны для создания новых статей (`term.md`, `character.md`, `route.md`, `analysis.md`, `history.md`).
- `generator/` — модули парсера Wiki-Markdown, загрузчика и Jinja2-рендерера.
- `templates/` — HTML-шаблоны интерфейса FandomDesktop.
- `static/` — стили (`css/fandom.css`), клиентские скрипты (`js/wiki.js`), иконки (`img/`).
- `build.py` — точка входа сборки сайта.
- `docs/` — готовый статический сайт для GitHub Pages (включает `.nojekyll`).

## Сборка и локальный просмотр

Обычная сборка в папку `docs/`:

```bash
python build.py
```

Строгая проверка разметки и метаданных:

```bash
python build.py --strict
```

Строгая проверка + ошибка при наличии неразрешённых красных ссылок:

```bash
python build.py --strict --strict-links
```

Сборка и запуск локального HTTP-сервера на `http://127.0.0.1:8000`:

```bash
python build.py --serve
```

Все пути в сгенерированном HTML относительны, а индекс поиска подключается через `search-index.js`, поэтому собранный сайт в `docs/` открывается как на `github.io`, так и напрямую по `file://`.

## Как добавить новую статью

1. Скопируйте подходящий шаблон из `archetypes/` в нужную подпапку `content/` (например, `content/world/porridzh.md` или `content/characters/olga.md`).
2. Заполните YAML-шапку и разделы по правилам [STYLE_GUIDE.md](STYLE_GUIDE.md) — в качестве источников указывайте только человеко-читаемые названия из «Леса памяти» (рут, день и ивент, либо рут и концовку без привязки ко дню).
3. Выполните `python build.py --strict` — статья автоматически появится в нужном разделе, категориях, поиске и перекрёстных ссылках.

## Публикация на GitHub Pages

1. Создайте отдельный репозиторий на GitHub и залейте содержимое папки `wiki` (включая папку `docs/`).
2. Откройте **Settings → Pages** в репозитории.
3. В разделе **Build and deployment** выберите **Deploy from a branch**, ветка `main`, папка `/docs`.
4. Сохраните настройки — через 1–2 минуты вики станет доступна по адресу `https://<username>.github.io/<repo>/`.
