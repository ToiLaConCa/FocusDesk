"""The one place that asks this machine what day it is. Everything counted per day goes by it, so all of it turns over at the same moment."""
from datetime import date, datetime


def now() -> datetime:
    """Local time of this machine. The tests put their own clock here."""
    return datetime.now()


def today() -> date:
    return now().date()


def today_str() -> str:
    return today().isoformat()
