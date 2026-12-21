"""Fingerprint unlock from the Android app: it signs as WEBAUTHN_APP_ORIGIN, not as the website."""

import hashlib
import json
import struct

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import bytes_to_base64url as b64

from tests.conftest import H, auth, onboarded

APP = 'android:com.kredo.app'


class Phone:
    """Makes the same bytes as the app (kredomobile/lib/core/biometric.dart), with a real P-256 key."""

    def __init__(self, origin=APP):
        self.key, self.origin = ec.generate_private_key(ec.SECP256R1()), origin

    def _client(self, kind, challenge):
        return json.dumps({'type': kind, 'challenge': challenge, 'origin': self.origin, 'crossOrigin': False}).encode()

    def create(self, options):
        self.id = hashlib.sha256(options['challenge'].encode()).digest()
        n = self.key.public_key().public_numbers()
        cose = (bytes.fromhex('a5010203262001215820') + n.x.to_bytes(32, 'big') + bytes.fromhex('225820') + n.y.to_bytes(32, 'big'))
        data = (hashlib.sha256(options['rp']['id'].encode()).digest() + b'\x45' + bytes(4) + bytes(16)
                + struct.pack('>H', len(self.id)) + self.id + cose)
        att = b'\xa3\x63fmt\x64none\x67attStmt\xa0\x68authData\x58' + bytes([len(data)]) + data
        return self._wrap({'clientDataJSON': b64(self._client('webauthn.create', options['challenge'])), 'attestationObject': b64(att)})

    def sign(self, options, key=None):
        client = self._client('webauthn.get', options['challenge'])
        data = hashlib.sha256(options['rpId'].encode()).digest() + b'\x05' + bytes(4)
        sig = (key or self.key).sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return self._wrap({'clientDataJSON': b64(client), 'authenticatorData': b64(data), 'signature': b64(sig), 'userHandle': None})

    def _wrap(self, response):
        return {'id': b64(self.id), 'rawId': b64(self.id), 'type': 'public-key', 'response': response, 'clientExtensionResults': {}}


def turn_on(c, token, phone):
    r = c.post('/v1/security/webauthn/register/options', json={}, headers=auth(token))
    return c.post('/v1/security/webauthn/register/verify', headers=auth(token),
                  json={'credential': phone.create(r.json()['response']['options']), 'label': 'Kredo app (Android)'})


def unlock(c, phone, key=None):
    r = c.post('/v1/authentication/webauthn/options', json={}, headers=H)
    return c.post('/v1/authentication/webauthn/verify', headers=H, json={'credential': phone.sign(r.json()['response']['options'], key)})


@pytest.fixture
def customer(app, sent_otps):
    return onboarded(app, sent_otps)


def test_app_turns_on_fingerprint_and_unlocks(customer):
    c, token = customer
    phone = Phone()
    assert turn_on(c, token, phone).status_code in (200, 201)
    first = unlock(c, phone)
    assert first.status_code == 200 and first.json()['response']['access_token']
    assert unlock(c, phone).status_code == 200                       # the counter stays 0, so again must work


def test_another_key_cannot_unlock(customer):
    c, token = customer
    phone = Phone()
    turn_on(c, token, phone)
    assert unlock(c, phone, key=ec.generate_private_key(ec.SECP256R1())).status_code in (400, 401)


def test_unknown_app_or_site_is_refused(customer):
    c, token = customer
    for origin in ('android:com.other.app', 'https://evil.example'):
        assert turn_on(c, token, Phone(origin)).status_code == 400


def test_app_fingerprints_can_be_switched_off(app, customer, monkeypatch):
    c, token = customer
    monkeypatch.setitem(app.config, 'WEBAUTHN_APP_ORIGIN', '')
    assert turn_on(c, token, Phone()).status_code == 400
