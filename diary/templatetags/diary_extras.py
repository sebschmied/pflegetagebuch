from django import template

register = template.Library()


@register.filter
def get(mapping, key):
    try:
        return mapping.get(key, "")
    except AttributeError:
        return ""


@register.filter
def has(values, value):
    return isinstance(values, list) and value in values
