"""Development-only demo data: extra linked cards for one user, so the dashboard can be seen
with more than one card.

Never run automatically and refused outside DEV. Every row it writes is tagged so it
can be removed again without touching real data:
    linked_cards.identifiers = {"demo": true}

    python manage.py seed-demo                       # most recently created user
    python manage.py seed-demo --mobile +919xxxxxxxxx
    python manage.py seed-demo --clear               # remove the demo rows only
"""

from datetime import timedelta

from portal.settings import config

from portal import db
from portal.models.base import utcnow
from portal.models.card_providers import CardProviders
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.users import Users

#   card provider code  last4
CARDS = [('HDFC', '4417'), ('AXIS', '9021')]


def clear_demo_data(user):
    cards = [c for c in LinkedCards.query.filter_by(user_id=user.user_id) if (c.identifiers or {}).get('demo')]
    for c in cards:
        db.session.delete(c)
    db.session.commit()
    return {'cards': len(cards)}


def seed_demo_data(mobile=None):
    if config['APP_ENV'] != 'DEV':
        raise RuntimeError('Demo data can only be seeded with APP_ENV=DEV.')
    user = (Users.query.filter_by(mobile_number=mobile).first() if mobile
            else Users.query.order_by(Users.created_on.desc()).first())
    if user is None:
        raise RuntimeError('No user found — sign up in the app first, then seed.')

    clear_demo_data(user)
    now = utcnow()
    cards = []
    for code, last4 in CARDS:
        cp = CardProviders.query.filter_by(code=code).first()
        if cp:
            cards.append(LinkedCards(user_id=user.user_id, provider_id=cp.provider_id, last4=last4,
                                     identifiers={'demo': True}, verification_method='MOBILE_OTP',
                                     status=LinkedCardStatus.LINKED, is_primary=False,
                                     verified_at=now - timedelta(days=40)))
    db.session.add_all(cards)
    db.session.commit()
    return {'user': user.full_name or user.masked_mobile, 'cards': len(cards)}
