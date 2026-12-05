"""
Server side of the status poll's id-replace protocol (see status.js
handleIdReplacements): content keyed by element id, with a hash per
element so the client replaces an element only when its content changed.
Anything else that replaces one of those elements must stamp the same
hash, or the next poll will replace it again.
"""
import hashlib
import re

ID_REPLACE_HASH_ATTR = 'hi-id-replace-hash'

# Django re-masks the CSRF token on every render, so its value is noise
# for change detection. A token already in the page stays valid for the
# session, so skipping a replace that differs only by token is safe.
_CSRF_TOKEN_VALUE_RE = re.compile( r'(name="csrfmiddlewaretoken" value=")[^"]*(")' )


def id_replace_hash( html_str : str ) -> str:
    normalized_html_str = _CSRF_TOKEN_VALUE_RE.sub( r'\1\2', html_str )
    return hashlib.md5( normalized_html_str.encode( 'utf-8' )).hexdigest()
