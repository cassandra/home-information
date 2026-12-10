"""
Server side of the status poll's id-replace protocol (see status.js
handleIdReplacements): content keyed by element id, with a hash per
element so the client replaces an element only when its content changed.
Anything else that replaces one of those elements must stamp the same
hash, or the next poll will replace it again.
"""
import hashlib
import re

# Also used as a literal in status.js handleIdReplacements.
ID_REPLACE_HASH_ATTR = 'hi-id-replace-hash'

# Django re-masks the CSRF token on every render, so its value is noise
# for change detection. Ignoring it leaves the token already in the page,
# which stays valid until the CSRF secret rotates (e.g., on sign-in); like
# every other form on the page, a stale token then needs a page reload.
_CSRF_TOKEN_VALUE_RE = re.compile( r'(name="csrfmiddlewaretoken" value=")[^"]*(")' )


def id_replace_hash( html_str : str ) -> str:
    normalized_html_str = _CSRF_TOKEN_VALUE_RE.sub( r'\1\2', html_str )
    return hashlib.md5( normalized_html_str.encode( 'utf-8' )).hexdigest()
