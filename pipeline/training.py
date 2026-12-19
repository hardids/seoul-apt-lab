"""Shared rolling windows for collection, evaluation and daily predictions."""
import datetime as dt


RECENT_DAYS = 365
FIT_DAYS = 2 * RECENT_DAYS
OLDER_WEIGHT = .4
COMPARABLE_DAYS = 365
MONTH_BUFFER = 30  # Training features use the first day of the contract month.
HOLDOUT_OFFSET = 59
# Include the collection day and enough lookback for the earliest holdout label.
HISTORY_DAYS = FIT_DAYS + COMPARABLE_DAYS + MONTH_BUFFER + HOLDOUT_OFFSET + 1


def before(cutoff, days):
    end = dt.date(cutoff//10000, cutoff//100%100, cutoff%100)
    return int((end - dt.timedelta(days=days)).strftime('%Y%m%d'))
