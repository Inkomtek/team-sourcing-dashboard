from django import template

register = template.Library()


@register.filter
def rupiah(value):
    """12500000 -> 'Rp 12.500.000'; kosong -> ''."""
    if value in (None, ""):
        return ""
    return "Rp " + f"{int(value):,}".replace(",", ".")
