from datetime import date, timedelta

from django.utils import timezone

from .models import Projekt

TIMELINE_DEFAULT_DURATION_DAYS = 7
PX_PER_DAY = 24


def build_timeline_context(user):
    projekte = (
        Projekt.objects.filter(meilenstein__jahresziel__user=user)
        .select_related("meilenstein", "meilenstein__jahresziel")
        .order_by("meilenstein__jahresziel_id", "meilenstein_id", "id")
    )
    scheduled = [p for p in projekte if p.start_date and p.end_date]
    unscheduled = [p for p in projekte if not (p.start_date and p.end_date)]

    today = timezone.localdate()
    if scheduled:
        window_start = min(p.start_date for p in scheduled) - timedelta(days=7)
        window_end = max(p.end_date for p in scheduled) + timedelta(days=30)
    else:
        window_start = today - timedelta(days=7)
        window_end = today + timedelta(days=90)
    total_days = max(1, (window_end - window_start).days)

    months = []
    cursor = date(window_start.year, window_start.month, 1)
    while cursor <= window_end:
        offset_days = (cursor - window_start).days
        if offset_days >= 0:
            months.append({"label": cursor.strftime("%b %Y"), "left_px": offset_days * PX_PER_DAY})
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)

    bars = []
    for p in scheduled:
        start_offset = (p.start_date - window_start).days
        duration_days = max(1, (p.end_date - p.start_date).days)
        bars.append(
            {
                "projekt": p,
                "left_px": start_offset * PX_PER_DAY,
                "width_px": duration_days * PX_PER_DAY,
            }
        )

    return {
        "bars": bars,
        "unscheduled": unscheduled,
        "window_start": window_start,
        "total_days": total_days,
        "timeline_width_px": total_days * PX_PER_DAY,
        "px_per_day": PX_PER_DAY,
        "months": months,
        "today_left_px": (today - window_start).days * PX_PER_DAY,
        "default_duration_days": TIMELINE_DEFAULT_DURATION_DAYS,
    }
