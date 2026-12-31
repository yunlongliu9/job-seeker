"""One-time loopback authorization for a Google Desktop app. Gmail read-only."""
import argparse
import hashlib
import json
import os
import secrets
import webbrowser
from base64 import urlsafe_b64encode
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .mail import google


def authorize(client):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    scope = 'https://www.googleapis.com/auth/gmail.readonly'
    codes = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            params = parse_qs(urlsplit(self.path).query)
            if params.get('state') != [state] or not params.get('code'):
                self.send_error(400)
                return
            codes.append(params['code'][0])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Code received. Return to your terminal.')

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        server.timeout = 180
        redirect = f'http://127.0.0.1:{server.server_port}/'
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(dict(
            client_id=client['client_id'], redirect_uri=redirect, response_type='code',
            scope=scope, state=state, access_type='offline', prompt='consent',
            code_challenge_method='S256', code_challenge=challenge))
        if not webbrowser.open(url):
            print(url)
        server.handle_request()
    if not codes:
        raise SystemExit('Authorization did not complete')
    creds = {k: client[k] for k in ('client_id', 'client_secret')}
    response = google('https://oauth2.googleapis.com/token', fields=dict(
        **creds, code=codes[0], code_verifier=verifier, redirect_uri=redirect, grant_type='authorization_code'))
    return dict(**creds, refresh_token=response['refresh_token'])


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('desktop_json', type=Path)
    args = parser.parse_args()
    client = json.loads(args.desktop_json.read_text())['installed']
    path = Path('private/gmail.json')
    path.parent.mkdir(exist_ok=True)
    data = authorize(client)
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    print('Saved private/gmail.json. Do not commit this file.')
