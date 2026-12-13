from dataclasses import dataclass
from html import escape
import re
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Field:
    label: str
    maxlength: int
    default: str = ""
    required: bool = False
    rows: int = 0
    input_type: str = "text"
    placeholder: str = ""


EDITOR_SECTIONS = {
    "texts": {
        "label": "Тексты",
        "title": "Тексты на главной",
        "anchor": "top",
        "help": "Начните с заголовка. Продолжение, цветной акцент и описания можно оставить пустыми.",
        "fields": {
            "headline_first": Field("Заголовок — первая строка", 48, "Сайты, которые", required=True),
            "headline_second": Field("Заголовок — продолжение", 48, "работают"),
            "headline_accent": Field("Цветной текст в конце заголовка", 28, "на вас."),
            "hero_description": Field("Описание под заголовком", 220, "Разрабатываем сайты для бизнеса — от структуры и дизайна до запуска.", rows=2),
            "services_intro": Field("Вступление в разделе «Услуги»", 260, "Берём на себя дизайн и разработку. Подбираем структуру и функции под то, что посетитель должен сделать на сайте.", rows=3),
            "contact_description": Field("Приглашение в разделе «Связь»", 250, "Расскажите, какой сайт нужен и что он должен делать. Предложим формат и сориентируем по стоимости.", rows=3),
        },
    },
    "contacts": {
        "label": "Контакты",
        "title": "Способы связи",
        "anchor": "contact",
        "help": "Укажите номер WhatsApp с кодом страны. Для Telegram и Instagram подойдут @имя или ссылка на профиль. Пустое поле скрывает кнопку.",
        "fields": {
            "whatsapp": Field("Номер WhatsApp", 35, "+7 988 927-76-51", input_type="tel", placeholder="+7 900 000-00-00"),
            "telegram": Field("Telegram", 240, placeholder="@username"),
            "instagram": Field("Instagram", 240, "@magram.ib", placeholder="@username"),
        },
    },
    "portfolio": {
        "label": "Портфолио",
        "title": "Папки портфолио",
        "anchor": "work",
        "help": "Отметьте папки, которые хотите показывать. Скрытые папки можно вернуть в любой момент.",
    },
    "seo": {
        "label": "Вкладка и поиск",
        "title": "Название и описание сайта",
        "anchor": "top",
        "help": "Эти тексты используются во вкладке, в поиске и в предпросмотре ссылки. Оставьте поле пустым, чтобы Loom подставил стандартный текст с актуальной стартовой ценой.",
        "fields": {
            "title": Field("Название вкладки и сайта в поиске", 90, placeholder="Loom — дизайн и разработка сайтов"),
            "description": Field("Описание для поиска и предпросмотра ссылки", 200, rows=3),
        },
    },
}
PROJECTS = {
    "cafe": ("Chocodips", "chocodips.webp"),
    "impuls": ("IMPULS", "impuls.webp"),
    "auto": ("MagramAutoRus", "magram-autorus.webp"),
    "muharram": ("Muharram.islm", "muharram.webp"),
}
SITE_SLOT = re.compile(r"<!--site:([a-z_]+)-->(.*?)<!--/site:\1-->", re.DOTALL)
PROJECT_BLOCK = re.compile(r"<!--(folder|album):([a-z]+)-->(.*?)<!--/\1:\2-->", re.DOTALL)
FOLDER_INDEX = re.compile(r"<!--folder-index-->[0-9]+")
FOLDER_COUNT = re.compile(r"<!--folder-count-->[^<]+")
DEFAULT_INSTAGRAM_URL = "https://www.instagram.com/magram.ib?knvt=MWd2ZzZiaHd0b2V3Yg%3D%3D&utm_source=qr"


def default_values(section):
    if section == "portfolio":
        return {"visible": list(PROJECTS)}
    return {name: field.default for name, field in EDITOR_SECTIONS[section]["fields"].items()}


def whatsapp_number(value):
    digits = re.sub(r"[^0-9]", "", value)
    if not re.fullmatch(r"\+?[0-9 ()-]+", value) or not re.fullmatch(r"[1-9][0-9]{6,14}", digits):
        raise ValueError("Введите номер с кодом страны, например +7 900 000-00-00.")
    if len(digits) == 11 and digits.startswith("7"):
        return f"+7 {digits[1:4]} {digits[4:7]}-{digits[7:9]}-{digits[9:]}"
    return f"+{digits}"


def profile_name(value, hosts, pattern):
    if "://" in value:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or url.netloc.lower() not in hosts:
            raise ValueError("Wrong profile URL")
        value = url.path.strip("/")
    name = value.removeprefix("@")
    if not re.fullmatch(pattern, name):
        raise ValueError("Invalid username")
    return f"@{name}"


def parse_section(section, form):
    if section == "portfolio":
        selected = form.getlist("visible")
        visible = [project for project in PROJECTS if project in selected]
        return {"visible": visible}, {} if len(visible) == len(selected) else {"visible": "Выберите папки из списка."}

    fields = EDITOR_SECTIONS[section]["fields"]
    values = {name: " ".join(form.get(name, "").split()) for name in fields}
    errors = {}
    for name, field in fields.items():
        if name not in form or (field.required and not values[name]):
            errors[name] = "Заполните это поле."
        elif len(values[name]) > field.maxlength:
            errors[name] = f"Не более {field.maxlength} символов."

    if section == "contacts":
        if values["whatsapp"] and "whatsapp" not in errors:
            try:
                values["whatsapp"] = whatsapp_number(values["whatsapp"])
            except ValueError as error:
                errors["whatsapp"] = str(error)

        profiles = (
            ("telegram", {"t.me", "telegram.me", "www.t.me"}, r"[A-Za-z0-9_]{5,32}", "Telegram"),
            ("instagram", {"instagram.com", "www.instagram.com"}, r"[A-Za-z0-9._]{1,30}", "Instagram"),
        )
        for name, hosts, pattern, label in profiles:
            if values[name] and name not in errors:
                try:
                    values[name] = profile_name(values[name], hosts, pattern)
                except ValueError:
                    errors[name] = f"Укажите @имя или ссылку на профиль в {label}."

    return values, errors


def render_headline(texts):
    first = escape(texts["headline_first"])
    second = escape(texts["headline_second"])
    if texts["headline_accent"]:
        accent = escape(texts["headline_accent"])
        second = f'{second} <strong class="hero-accent">{accent}</strong>'.strip()
    return f"<span>{first}</span>" + (f' <span class="hero-line">{second}</span>' if second else "")


def render_contacts(contacts):
    whatsapp, telegram, instagram = (contacts[name] for name in ("whatsapp", "telegram", "instagram"))
    instagram_url = (
        DEFAULT_INSTAGRAM_URL if instagram == "@magram.ib" else f"https://www.instagram.com/{instagram[1:]}/"
    )
    channels = (
        (whatsapp, f'https://wa.me/{re.sub(r"[^0-9]", "", whatsapp)}', "WhatsApp", "whatsapp"),
        (telegram, f"https://t.me/{telegram[1:]}", "Telegram", "telegram"),
        (instagram, instagram_url, "Instagram Direct", "instagram"),
    )
    actions, details = [], []
    for value, url, label, icon in channels:
        if not value:
            continue
        style = "primary" if not actions else "outline"
        actions.append(
            f'<a class="button button--{style}" href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
            f'<svg class="icon" aria-hidden="true"><use href="#icon-{icon}"/></svg> {label} '
            '<svg class="icon button-arrow" aria-hidden="true"><use href="#icon-arrow-up"/></svg></a>'
        )
        details.append(f"<span>{escape(value)}</span>")

    if not actions:
        return "<p>Контакты пока не указаны.</p>"
    return f'<div class="contact-actions">{"".join(actions)}</div><p class="contact-details">{"".join(details)}</p>'


def render_portfolio(markup, visible):
    if not visible:
        return ""
    positions = {project: index for index, project in enumerate(visible, 1)}

    def project_block(match):
        kind, project, block = match.groups()
        if project not in positions:
            return ""
        if kind == "folder":
            return FOLDER_INDEX.sub(f"{positions[project]:02}", block, count=1)
        return block

    ending = "папка" if len(positions) == 1 else "папки"
    markup = FOLDER_COUNT.sub(f"{len(positions)} {ending}", markup, count=1)
    return PROJECT_BLOCK.sub(project_block, markup)


def render_site(document, sections):
    texts = sections["texts"]
    visible = sections["portfolio"]["visible"]
    share_title = sections["seo"]["title"]
    slots = {
        "headline": render_headline(texts),
        "hero_description": f'<p class="hero-description">{escape(texts["hero_description"])}</p>' if texts["hero_description"] else "",
        "services_intro": f'<p>{escape(texts["services_intro"])}</p>' if texts["services_intro"] else "",
        "contact_description": f'<p>{escape(texts["contact_description"])}</p>' if texts["contact_description"] else "",
        "contact_links": render_contacts(sections["contacts"]),
    }
    if not visible:
        slots.update(work_nav="", work_action="")
    if share_title:
        slots["share_title"] = f'<meta property="og:title" content="{escape(share_title)}">'

    def replace_slot(match):
        name, markup = match.groups()
        if name == "portfolio":
            return render_portfolio(markup, visible)
        return slots.get(name, markup)

    return SITE_SLOT.sub(replace_slot, document)
