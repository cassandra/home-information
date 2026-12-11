from dataclasses import dataclass, field
import os
import re
import sys
from typing import ClassVar, Dict, Tuple
import urllib.parse

from django.core.exceptions import ImproperlyConfigured


@dataclass
class EnvironmentSettings:
    """
    Encapsulates the parsing of the environment variables that are needed.

    Adding, removing, or renaming a field here also requires changes to
    deploy/env-generate.py, install.sh, and local.env.example. See
    docs/dev/shared/environment-variables.md for the full ritual.
    """

    # If the default value is "None" then the variable is required and its
    # absence will raise an ImproperlyConfigured error.  Optional
    # arguments should have a non-None value (empty string, zero, etc.)
    #
    DJANGO_SETTINGS_MODULE     : str           = None
    DJANGO_SERVER_PORT         : int           = 8000
    VERSION                    : str           = 'unknown'
    SECRET_KEY                 : str           = None
    DJANGO_SUPERUSER_EMAIL     : str           = None
    DJANGO_SUPERUSER_PASSWORD  : str           = None
    SITE_ID                    : str           = 1
    SITE_DOMAIN                : str           = 'localhost'
    SITE_NAME                  : str           = 'Home Information'
    ALLOWED_HOSTS              : Tuple[ str ]  = field( default_factory = tuple )
    CORS_ALLOWED_ORIGINS       : Tuple[ str ]  = field( default_factory = tuple )
    EXTRA_CSP_URLS             : Tuple[ str ]  = field( default_factory = tuple )
    DATABASES_NAME_PATH        : str           = None
    MEDIA_ROOT                 : str           = None
    ENCRYPTION_KEY      : str           = '-IvqgosaU7R6rychu4fdTd93OlWuAtD8gpJINa-qMog='
    REDIS_HOST                 : str           = 'localhost'
    REDIS_PORT                 : int           = 6379
    REDIS_PASSWORD             : str           = ''
    SUPPRESS_AUTHENTICATION    : bool          = True
    EMAIL_SUBJECT_PREFIX       : str           = ''
    DEFAULT_FROM_EMAIL         : str           = ''
    SERVER_EMAIL               : str           = ''
    EMAIL_HOST                 : str           = ''
    EMAIL_PORT                 : int           = 587
    EMAIL_HOST_USER            : str           = ''
    EMAIL_HOST_PASSWORD        : str           = ''
    EMAIL_USE_TLS              : bool          = False
    EMAIL_USE_SSL              : bool          = False

    # A CSP http(s) source does not reliably allow ws(s) connections to
    # the same origin on older WebKit, so those are listed explicitly.
    WEBSOCKET_SCHEME_MAP       : ClassVar[ Dict[ str, str ] ] = {
        'http': 'ws',
        'https': 'wss',
    }

    @property
    def extra_csp_websocket_urls(self) -> Tuple[ str, ... ]:
        """WebSocket equivalents of the http(s) EXTRA_CSP_URLS, for
        connect-src (e.g., live video served over WebSocket)."""
        websocket_urls = []
        for url in self.EXTRA_CSP_URLS:
            parsed_url = urllib.parse.urlsplit( url )
            websocket_scheme = self.WEBSOCKET_SCHEME_MAP.get( parsed_url.scheme )
            if websocket_scheme:
                websocket_urls.append( parsed_url._replace( scheme = websocket_scheme ).geturl() )
            continue
        return tuple( websocket_urls )

    @property
    def environment_name(self) -> str:
        """
        Extract environment name from DJANGO_SETTINGS_MODULE.
        """
        if not self.DJANGO_SETTINGS_MODULE:
            return 'unknown'
        
        parts = self.DJANGO_SETTINGS_MODULE.split('.')
        if len(parts) > 1:
            return parts[-1]
        return 'unknown'
    
    @classmethod
    def get( cls ) -> 'EnvironmentSettings':
        env_settings = EnvironmentSettings()
        
        ###########
        # Core Django Settings

        # DJANGO_SETTINGS_MODULE is parsed by Django before this module
        # ever executes.  We include it here for completeness so there is
        # one place to see all env vars required, but it is not used by the
        # application code itself.
        #
        env_settings.DJANGO_SETTINGS_MODULE = cls.get_env_variable(
            'DJANGO_SETTINGS_MODULE',
            env_settings.DJANGO_SETTINGS_MODULE,
        )
        try:
            env_settings.DJANGO_SERVER_PORT = int(
                cls.get_env_variable(
                    'DJANGO_SERVER_PORT',
                    env_settings.DJANGO_SERVER_PORT,
                )
            )
        except ( TypeError, ValueError ):
            pass
        # Read version from HI_VERSION file (single source of truth)
        version_file_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'HI_VERSION')
        try:
            with open(version_file_path, 'r') as f:
                env_settings.VERSION = f.read().strip()
        except (FileNotFoundError, IOError) as e:
            raise ImproperlyConfigured(f"Cannot read version file {version_file_path}: {e}")
        env_settings.SECRET_KEY = cls.get_env_variable(
            'DJANGO_SECRET_KEY',
            env_settings.SECRET_KEY,
        )
        env_settings.DJANGO_SUPERUSER_EMAIL = cls.get_env_variable(
            'DJANGO_SUPERUSER_EMAIL',
            env_settings.DJANGO_SUPERUSER_EMAIL,
        )
        env_settings.DJANGO_SUPERUSER_PASSWORD = cls.get_env_variable(
            'DJANGO_SUPERUSER_PASSWORD',
            env_settings.DJANGO_SUPERUSER_PASSWORD )

        ###########
        # Database and Media paths
        
        env_settings.DATABASES_NAME_PATH = cls.get_env_variable(
            'HI_DB_PATH',
            env_settings.DATABASES_NAME_PATH,
        )
        env_settings.MEDIA_ROOT = cls.get_env_variable(
            'HI_MEDIA_PATH',
            env_settings.MEDIA_ROOT,
        )
        env_settings.ENCRYPTION_KEY = cls.get_env_variable(
            'HI_ENCRYPTION_KEY',
            env_settings.ENCRYPTION_KEY,
        )

        ###########
        # Redis
        
        env_settings.REDIS_HOST = cls.get_env_variable(
            'HI_REDIS_HOST',
            env_settings.REDIS_HOST,
        )
        try:
            env_settings.REDIS_PORT = int( cls.get_env_variable(
                'HI_REDIS_PORT',
                env_settings.REDIS_PORT,
            ))
        except ( TypeError, ValueError ):
            pass
        # Stripped so that stray whitespace in an env file cannot be mistaken for
        # a configured password: empty means no authentication.
        env_settings.REDIS_PASSWORD = cls.get_env_variable(
            'HI_REDIS_PASSWORD',
            env_settings.REDIS_PASSWORD,
        ).strip()

        ###########
        # Email-related

        env_settings.EMAIL_SUBJECT_PREFIX = "%s " % cls.get_env_variable(
            'HI_EMAIL_SUBJECT_PREFIX',
            env_settings.EMAIL_SUBJECT_PREFIX,
        )
        env_settings.DEFAULT_FROM_EMAIL = cls.get_env_variable(
            'HI_DEFAULT_FROM_EMAIL',
            env_settings.DEFAULT_FROM_EMAIL,
        )
        env_settings.SERVER_EMAIL = cls.get_env_variable(
            'HI_SERVER_EMAIL',
            env_settings.SERVER_EMAIL,
        )
        env_settings.EMAIL_HOST = cls.get_env_variable(
            'HI_EMAIL_HOST',
            env_settings.EMAIL_HOST,
        )
        try:
            env_settings.EMAIL_PORT = int( cls.get_env_variable(
                'HI_EMAIL_PORT',
                env_settings.EMAIL_PORT,
            ))
        except ( TypeError, ValueError ):
            pass
        env_settings.EMAIL_HOST_USER = cls.get_env_variable(
            'HI_EMAIL_HOST_USER',
            env_settings.EMAIL_HOST_USER,
        )
        env_settings.EMAIL_HOST_PASSWORD = cls.get_env_variable(
            'HI_EMAIL_HOST_PASSWORD',
            env_settings.EMAIL_HOST_PASSWORD,
        )
        env_settings.EMAIL_USE_TLS = cls.to_bool( cls.get_env_variable(
            'HI_EMAIL_USE_TLS',
            env_settings.EMAIL_USE_TLS,
        ))
        if env_settings.EMAIL_USE_TLS:
            env_settings.EMAIL_USE_SSL = False
        else:
            env_settings.EMAIL_USE_SSL = cls.to_bool( cls.get_env_variable(
                'HI_EMAIL_USE_SSL',
                env_settings.EMAIL_USE_SSL,
            ))

        ###########
        # Extras to satisfy security requirements:
        #   - Django strict host checking
        #   - web browser CORS/CSP issues

        allowed_host_list = [
            '127.0.0.1',
            'localhost',
        ]
        cors_allowed_origins_list = [
            f'http://127.0.0.1:{env_settings.DJANGO_SERVER_PORT}',
            f'http://localhost:{env_settings.DJANGO_SERVER_PORT}',
        ]

        extra_host_urls_str = cls.get_env_variable( 'HI_EXTRA_HOST_URLS', '' )
        if extra_host_urls_str:
            host_url_tuple_list = cls.parse_url_list_str(
                extra_host_urls_str, source_var = 'HI_EXTRA_HOST_URLS' )
            
            # Assume first extra host is the SITE_DOMAIN, but this does not
            # matter until the Django "sites" feature needs to be used (if
            # ever).
            #
            if host_url_tuple_list:
                env_settings.SITE_DOMAIN = host_url_tuple_list[0][0]
                
            for host, url in host_url_tuple_list:
                allowed_host_list.append( host )
                cors_allowed_origins_list.append( url )
                continue
        
        extra_csp_urls_str = cls.get_env_variable( 'HI_EXTRA_CSP_URLS', '' )
        if extra_csp_urls_str:
            host_url_tuple_list = cls.parse_url_list_str(
                extra_csp_urls_str, source_var = 'HI_EXTRA_CSP_URLS' )
            for host, url in host_url_tuple_list:
                cors_allowed_origins_list.append( url )
                continue

        if allowed_host_list:
            env_settings.ALLOWED_HOSTS += tuple( allowed_host_list )

        # For now, forego any fine-grained control of the allowed urls for CORS and CSP
        if cors_allowed_origins_list:
            env_settings.CORS_ALLOWED_ORIGINS += tuple( cors_allowed_origins_list )
            env_settings.EXTRA_CSP_URLS += tuple( cors_allowed_origins_list )

        ###########
        # Application-specific

        env_settings.SUPPRESS_AUTHENTICATION = cls.to_bool( cls.get_env_variable(
            'HI_SUPPRESS_AUTHENTICATION',
            env_settings.SUPPRESS_AUTHENTICATION,
        ))
        
        return env_settings
    
    @classmethod
    def get_env_variable( cls, var_name, default = None ) -> str:
        try:
            return os.environ[var_name]
        except KeyError:
            if default is not None:
                return default
            error_msg = "Set the %s environment variable" % var_name
            raise ImproperlyConfigured(error_msg)

    @classmethod
    def to_bool( cls, value: object ) -> bool:
        if isinstance( value, bool ):
            return value
        if isinstance( value, str ):
            truthy_values = {'true', '1', 'on', 'yes', 'y', 't', 'enabled'}
            return value.strip().lower() in truthy_values
        return bool( value )

    @classmethod
    def parse_url_list_str( cls, a_string : str, source_var : str = 'HI_EXTRA_HOST_URLS' ):
        url_str_list = re.split( r'[\s\;\,]+', a_string )
        host_url_tuple_list = list()
        for url_str in url_str_list:
            if not url_str:
                continue
            try:
                parsed_url = cls.parse_url( url_str )
                scheme = parsed_url.scheme
                host = parsed_url.hostname
                port = parsed_url.port
                if port:
                    normalized_url_str = f'{scheme}://{host}:{port}'
                else:
                    normalized_url_str = f'{scheme}://{host}'
                host_url_tuple_list.append( ( host, normalized_url_str ) )

            except ( TypeError, ValueError ):
                # Loud, actionable feedback rather than a silent drop. Without
                # this, a bare hostname (exactly what Django's DisallowedHost
                # error tells users to add) is discarded with no signal. This
                # runs during settings construction, before Django logging is
                # configured, so write to stderr — it surfaces in `docker logs`
                # / compose output at startup, where the user is already looking.
                # The example is fixed (not built from the bad input, which
                # could produce a nonsense suggestion).
                print(
                    f"WARNING: {source_var} value '{url_str}' was ignored — entries "
                    f"must be full URLs including the scheme and the port you browse "
                    f"to, e.g. 'http://myhost:9411'. See Installation.md.",
                    file = sys.stderr,
                )
            continue
        return host_url_tuple_list
            
    @classmethod
    def parse_url( cls, url_str : str ) -> urllib.parse.ParseResult:
        if not url_str:
            raise ValueError()
        try:
            parsed_url = urllib.parse.urlparse( url_str )
            if not ( parsed_url.scheme and parsed_url.netloc ):
                raise ValueError()
            return parsed_url
        except TypeError:
            pass
        raise ValueError()
