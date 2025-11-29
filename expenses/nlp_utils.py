import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

import dateparser


@dataclass
class QuickAddResult:
    amount: Optional[float]
    date: date
    description: str


def _extract_amount(text: str) -> tuple[Optional[float], str]:
    cleaned = text.replace(',', '')
    match = re.search(r'(\d+(?:\.\d{1,2})?)', cleaned)
    if not match:
        return None, text

    amount_str = match.group(1)
    try:
        amount = float(amount_str)
    except ValueError:
        return None, text

    remainder = cleaned.replace(amount_str, '', 1)
    return amount, remainder.strip()


def _extract_date(text: str) -> date:
    parsed = dateparser.parse(
        text,
        settings={
            'PREFER_DATES_FROM': 'past',
            'RELATIVE_BASE': datetime.combine(date.today(), datetime.min.time()),
        }
    )
    if parsed is None:
        return date.today()
    parsed_date = parsed.date()
    if parsed_date > date.today():
        return date.today()
    return parsed_date


def parse_quick_add_text(text: str) -> QuickAddResult:
    normalized = text.strip()
    if not normalized:
        return QuickAddResult(amount=None, date=date.today(), description='')

    amount, remainder = _extract_amount(normalized)
    chosen_date = _extract_date(remainder if remainder else normalized)

    description = remainder if remainder else normalized

    return QuickAddResult(amount=amount, date=chosen_date, description=description.strip())

