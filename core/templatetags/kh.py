from django import template
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.formats import number_format
from django.utils.safestring import mark_safe
from django.utils.timesince import timesince
from django.utils.translation import gettext, ngettext

register = template.Library()

# Muted, earthy avatar tones (picked by hand, not generated)
AVATAR_TONES = ["#8C5A3C", "#5E6B3A", "#3F5A66", "#7A4E63", "#9A7B3F", "#4F4A42", "#6B4A3A"]


@register.simple_tag
def avatar(user, size=36):
    if user is None:
        return ""
    tone = AVATAR_TONES[(user.pk or 0) % len(AVATAR_TONES)]
    return format_html(
        '<span class="avatar" style="--size:{}px;--tone:{}" aria-hidden="true">{}</span>',
        size, tone, user.initials or "?")


@register.simple_tag
def stars(value, count=None):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        v = 0
    full = int(round(v))
    html = '<span class="stars" title="{} / 5">'.format(number_format(v, 1))
    html += "".join('<i class="on">★</i>' if i < full else "<i>★</i>" for i in range(5))
    html += "</span>"
    if count is not None:
        reviews = ngettext("%(n)d review", "%(n)d reviews", count) % {"n": count}
        html += f' <span class="muted small">{number_format(v, 1)} · {reviews}</span>'
    return mark_safe(html)


@register.simple_tag
def trade_icon(trade, size=28):
    key = getattr(trade, "icon", trade) or "generic"
    return format_html('<img class="trade-ico" src="{}" width="{}" height="{}" alt="">',
                       static(f"img/trades/{key}.svg"), size, size)


@register.filter
def status_tag(obj):
    """Small rubber-stamp label for a status."""
    status = getattr(obj, "status", obj)
    label = obj.get_status_display() if hasattr(obj, "get_status_display") else str(status)
    return format_html('<span class="stamp st-{}">{}</span>', status, label)


@register.simple_tag(takes_context=True)
def qs(context, **kwargs):
    """Current query string with some parameters replaced."""
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            q.pop(k, None)
        else:
            q[k] = v
    return "?" + q.urlencode()


@register.filter
def money(v):
    if v is None:
        return gettext("not set")
    v = float(v)
    return f"{v:,.0f} TND".replace(",", " ") if v == int(v) else f"{v:,.2f} TND".replace(",", " ")


@register.filter
def ago(value):
    """Time since a moment, largest unit only ("2 hours", not "2 hours, 23 minutes")."""
    return timesince(value, depth=1) if value else ""


@register.filter
def report_reason(text):
    """A report reason is stored as "English kind: details"; show the kind in the page's language."""
    kind, sep, rest = (text or "").partition(": ")
    return gettext(kind) + sep + rest if kind else text
