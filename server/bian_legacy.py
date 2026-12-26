"""Transport for the optional older Hub. Never forward a bearer on redirects."""

import os
import urllib.request
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def legacy_url():
    base = os.environ.get("BIAN_LEGACY_HUB", "").rstrip("/")
    u = urlsplit(base)
    if (
        not u.hostname
        or u.username is not None
        or u.password is not None
        or u.query
        or u.fragment
        or not (
            u.scheme == "https"
            or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))
        )
    ):
        raise ValueError("configure a trusted Hub URL")
    return base
