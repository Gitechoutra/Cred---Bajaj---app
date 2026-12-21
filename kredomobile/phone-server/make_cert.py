"""Certificates for testing Kredo on a phone over your own Wi-Fi.

ca.key / ca.pem : made once. The app trusts ca.pem, so keep ca.key on this computer. It can only vouch for
                  number addresses such as 192.168.1.5, never for a website's name.
server.pem      : remade whenever this computer's address changes. Usage: python make_cert.py <ip> [<ip> ...]"""
import datetime as dt
import ipaddress
import os
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'certs')
NOW = dt.datetime.now(dt.timezone.utc)
START = NOW - dt.timedelta(days=1)


def path(name):
    return os.path.join(DIR, name)


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def write(file, data):
    with open(path(file), 'wb') as f:
        f.write(data)


def key_pem(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def make_ca():
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder().subject_name(name('Kredo test CA')).issuer_name(name('Kredo test CA'))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(START).not_valid_after(NOW + dt.timedelta(days=730))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.NameConstraints([x509.DNSName('kredo.test')], None), critical=True)  # phones can't read limits on IP ranges
            .sign(key, hashes.SHA256()))
    write('ca.key', key_pem(key))
    write('ca.pem', cert.public_bytes(serialization.Encoding.PEM))


def main(ips):
    os.makedirs(DIR, exist_ok=True)
    if not (os.path.exists(path('ca.key')) and os.path.exists(path('ca.pem'))):
        make_ca()
    with open(path('ca.key'), 'rb') as f:
        ca_key = serialization.load_pem_private_key(f.read(), None)
    with open(path('ca.pem'), 'rb') as f:
        ca = x509.load_pem_x509_certificate(f.read())
    key = ec.generate_private_key(ec.SECP256R1())
    names = [x509.IPAddress(ipaddress.ip_address(i)) for i in dict.fromkeys([*ips, '127.0.0.1', '10.0.2.2'])]
    cert = (x509.CertificateBuilder().subject_name(name('Kredo test server')).issuer_name(ca.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(START).not_valid_after(NOW + dt.timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    write('server.key', key_pem(key))
    write('server.pem', cert.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM))


if __name__ == '__main__':
    main(sys.argv[1:])
