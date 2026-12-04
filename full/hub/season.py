from django.utils import timezone

# Kuartal -> (nama, emoji)
SEASONS = {
    1: ("Spring", "🌸"),
    2: ("Summer", "☀️"),
    3: ("Fall", "🍂"),
    4: ("Winter", "❄️"),
}


def current_season(today=None):
    month = (today or timezone.localdate()).month
    name, emoji = SEASONS[(month - 1) // 3 + 1]
    return {"name": name, "emoji": emoji}


def season(request):
    return {"season": current_season()}
