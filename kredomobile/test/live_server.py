"""A throwaway Kredo server for test/live_test.dart: the real backend with an empty in-memory database. Codes are kept here instead
of being sent, and a stand-in phone makes and uses the fingerprint key. From the backend folder:

    venv/Scripts/python ../kredomobile/test/live_server.py
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.getcwd())
os.environ['APP_ENV'] = 'TEST'

import uvicorn  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from portal import create_app, db  # noqa: E402
from portal.routes.authentication import routes as sign_in  # noqa: E402
from portal.routes.cards import routes as cards  # noqa: E402
from portal.seeders import run_all_seeders  # noqa: E402

kredo = create_app('TEST')
db.drop_all()
db.create_all()
run_all_seeders()
codes, key = {}, ec.generate_private_key(ec.SECP256R1())


def keep(to, code, *_, **__):
    codes[to] = code
    return {'success': True, 'provider': 'test'}


sign_in.send_verification_email = sign_in.send_signup_code_email = cards.send_otp_sms = keep


def helper(path, body):
    if path == '/_test/codes':
        return codes
    if path == '/_test/key':
        n = key.public_key().public_numbers()
        return {'key': base64.b64encode(n.x.to_bytes(32, 'big') + n.y.to_bytes(32, 'big')).decode()}
    return {'signature': base64.b64encode(key.sign(base64.b64decode(json.loads(body)['data']), ec.ECDSA(hashes.SHA256()))).decode()}


async def app(scope, receive, send):
    if scope['type'] != 'http' or not scope['path'].startswith('/_test/'):
        return await kredo(scope, receive, send)
    body, more = b'', True
    while more:
        m = await receive()
        body, more = body + m.get('body', b''), m.get('more_body', False)
    await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'content-type', b'application/json')]})
    await send({'type': 'http.response.body', 'body': json.dumps(helper(scope['path'], body)).encode()})


uvicorn.run(app, host='127.0.0.1', port=5099, log_level='warning')
