"""The customer's money in one place:

    /dashboard       totals for Home (cards, dues, loans, spending, rewards)
    /insights        spending, utilization, alerts and suggestions, from the customer's own records
    /credit-scores   scores the customer recorded from their bureau report (never estimated)
    /transactions    every transaction: search, filters, CSV, PDF receipt
    /rewards         points, offers, referrals
    /notifications   in-app notifications
"""

import logging

from fastapi import APIRouter

router = APIRouter(tags=['money'])

logger = logging.getLogger('lendease.money')

from . import card_insights, coin_store, insights, notifications, rewards, transactions  # noqa: E402,F401
