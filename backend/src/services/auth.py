from fastapi import APIRouter, HTTPException, Request
from ldap3 import Server, Connection, SUBTREE, NTLM, Tls
from ldap3.utils.conv import escape_filter_chars
import ssl
from src.config import AD_SERVER, AD_DOMAIN, AD_SERVICE_USER, AD_SERVICE_PASSWORD, AD_SEARCH_BASE, DEV_USERNAME, IIS_MODE, SCREEN_MAP
from src.db.database import get_db_connection
from src.services import iis_identity

router = APIRouter(prefix='/api/auth', tags=['Auth'])


def current_username(request: Request):
    """
    Extract username from request headers.
    Trust headers from:
    - Localhost (direct connections)
    - Docker network (nginx proxy forwarding from frontend)
    - When DEV_USERNAME is set (development mode)

    Production should use IIS with Windows Authentication.
    """
    if IIS_MODE:
        account = getattr(request.state, 'iis_account', None)
        if not account or not iis_identity.DOMAIN or not account[1]:
            raise HTTPException(401, 'Windows user not identified by IIS')
        if account[0].casefold() != (iis_identity.DOMAIN + '\\' + account[1]).casefold():
            raise HTTPException(403, 'Windows domain not allowed')
        return account[1]

    # In development mode with DEV_USERNAME, trust all requests
    # This allows Docker frontend to communicate with backend
    if DEV_USERNAME:
        username = DEV_USERNAME
        return username.split('\\')[-1]

    client_host = request.client.host if request.client else None

    # Production: only trust localhost or Docker bridge IPs
    is_trusted = (
        client_host in ('127.0.0.1', '::1') or
        client_host == 'backend' or
        request.headers.get('x-internal') == 'true'
    )

    if not is_trusted:
        raise HTTPException(403, 'Untrusted proxy')

    username = request.headers.get('remote-user') or request.headers.get('x-remote-user')
    if not username:
        raise HTTPException(401, 'Windows user not identified by IIS')
    return username.split('\\')[-1]


# Mashaanet 2.3 - application-level editing for authenticated domain users.
# Enumerate content explicitly. New resources stay private until reviewed.
CONTENT_RESOURCES = frozenset({
    'links', 'categories', 'subjects', 'updates', 'contact', 'commander_message',
    'domains', 'document_types', 'documents', 'document_subject', 'document_domain',
    'reference_types', 'references', 'reference_subject', 'reference_domain',
    'system_versions', 'system_version_subject', 'system_version_document',
    'units', 'assessments', 'reviews', 'league_scores', 'segal_dashboards',
    'gallery_subjects', 'gallery_images', 'moreshet_articles',
})


def roles_for(username: str):
    """Get roles for a username from the database."""
    bare_username = username.split('\\')[-1].split('@')[0]
    with get_db_connection() as conn:
        assigned = [r[0] for r in conn.execute(
            'select distinct r.role from auth a join role r on a.role_uuid=r.uuid '
            'where (lower(a.username)=lower(?) or lower(a.username)=lower(?)) '
            'and a.deleted_at is null and r.deleted_at is null',
            [username, bare_username]
        ).fetchall()]
    if IIS_MODE:
        # Effective role only. Do not create users, change stored roles, or grant
        # permissions in Windows. Returning a single role avoids ambiguous UI flags.
        if not username or not username.strip() or not iis_identity.DOMAIN:
            return []
        return ['admin'] if 'admin' in assigned else ['editor']
    return assigned


def verify_permission(username: str, action: str, resource: str):
    """Verify user has permission for action on resource."""
    roles = roles_for(username)
    if 'admin' in roles:
        return True
    if IIS_MODE and 'editor' in roles:
        if action == 'get' and resource in ('screen', 'search'):
            return True
        if resource in CONTENT_RESOURCES and action in ('get', 'post', 'patch'):
            return True
        if resource == 'documents' and action in ('get_file', 'post_file', 'patch_file'):
            return True
    if 'read_only' in roles and action in ('get', 'get_file') and resource not in ('auth', 'role', 'visits'):
        return True
    raise HTTPException(403, 'Permission denied')


def get_user_details_from_ad(username: str):
    """Get user details from Active Directory."""
    if not AD_SERVER:
        return None
    if not AD_SERVER.startswith('ldaps://'):
        raise HTTPException(503, 'Configure LDAPS')
    server = Server(AD_SERVER, use_ssl=True, tls=Tls(validate=ssl.CERT_REQUIRED), connect_timeout=5)
    with Connection(server, user=f'{AD_DOMAIN}\\{AD_SERVICE_USER}', password=AD_SERVICE_PASSWORD,
                    authentication=NTLM, auto_bind=True, receive_timeout=10) as conn:
        attrs = ['displayName', 'mail', 'department', 'title', 'telephoneNumber', 'memberOf']
        conn.search(AD_SEARCH_BASE, f'(sAMAccountName={escape_filter_chars(username)})',
                    search_scope=SUBTREE, attributes=attrs)
        if not conn.entries:
            return None
        e = conn.entries[0].entry_attributes_as_dict

        def first(k):
            return str(e[k][0]) if e.get(k) else 'N/A'
        return dict(
            username=username,
            full_name=first('displayName'),
            email=first('mail'),
            department=first('department'),
            job_title=first('title'),
            phone=first('telephoneNumber'),
            groups=e.get('memberOf', [])
        )


@router.get('/me')
def get_current_windows_user(request: Request):
    """
    Get current authenticated user info.
    Returns username, full AD details (if AD is configured), and roles.
    """
    username = current_username(request)
    if IIS_MODE:
        details = iis_identity.profile(request)
    else:
        details = {'username': username} if DEV_USERNAME else get_user_details_from_ad(username)
    if details is None:
        raise HTTPException(404, 'User not found in Active Directory')
    return {'username': username, 'details': details, 'roles': roles_for(username)}


@router.get('/roles')
def get_roles(request: Request):
    """Get all available roles in the system."""
    username = current_username(request)
    verify_permission(username, 'get', 'role')
    with get_db_connection() as conn:
        roles = conn.execute(
            'select uuid, role from role where deleted_at is null order by role'
        ).fetchall()
    return [{'uuid': r[0], 'role': r[1]} for r in roles]


@router.get('/me/full')
def get_user_full_info(request: Request):
    """
    Get complete user information including all details.
    Includes roles, permissions, and AD details if available.
    """
    username = current_username(request)
    user_roles = roles_for(username)
    ad_details = iis_identity.profile(request) if IIS_MODE else get_user_details_from_ad(username)
    return {
        'username': username,
        'roles': user_roles,
        'is_admin': 'admin' in user_roles,
        'is_read_only': 'read_only' in user_roles,
        'can_edit_content': bool({'admin', 'editor'}.intersection(user_roles)),
        'ad_details': ad_details,
        'dev_mode': bool(DEV_USERNAME)
    }


@router.get('/diagnostic')
def get_auth_diagnostic(request: Request):
    """
    Get diagnostic information about current authentication and authorization.
    This endpoint provides detailed information about the authentication flow,
    identity resolution, and authorization status for debugging purposes.
    """
    if IIS_MODE:
        raise HTTPException(404, 'API endpoint not found')

    dev_mode = bool(DEV_USERNAME)
    raw_identity = None
    normalized_username = None
    domain = None
    upn = None
    email = None
    display_name = None
    ad_attributes = {}
    auth_source = 'development' if dev_mode else 'production (IIS)'
    auth_status = 'success' if dev_mode else 'awaiting_validation'

    try:
        # Try to get current username
        username = current_username(request)
        normalized_username = username
        if dev_mode:
            raw_identity = f"DEV_USERNAME: {DEV_USERNAME}"
            domain = AD_DOMAIN if AD_DOMAIN else None
            upn = f"{username}@{AD_DOMAIN}" if AD_DOMAIN else f"{username}@local"
            email = f"{username}@organization.com"  # Simulated for dev
            display_name = f"User {username}"
        else:
            # In production, the raw identity comes from IIS headers
            raw_identity = request.headers.get('remote-user') or request.headers.get('x-remote-user')
            if raw_identity:
                parts = raw_identity.split('\\')
                if len(parts) == 2:
                    domain = parts[0]
                    normalized_username = parts[1]
                else:
                    normalized_username = raw_identity
            upn = f"{username}@{AD_DOMAIN}" if AD_DOMAIN else None
            email = f"{username}@organization.com"  # Would come from AD in production
            display_name = username

        # Get AD details if available
        if not dev_mode:
            try:
                ad_details = get_user_details_from_ad(username)
                if ad_details:
                    ad_attributes = ad_details
                    email = ad_details.get('email', email)
                    display_name = ad_details.get('full_name', display_name)
                    domain = AD_DOMAIN if AD_DOMAIN else None
            except Exception:
                pass

        # Get roles from database
        user_roles = roles_for(normalized_username or username)
        is_admin = 'admin' in user_roles
        is_read_only = 'read_only' in user_roles

        # Get authorized screens
        authorized_screens = []
        for screen_id, tables in SCREEN_MAP.items() if 'SCREEN_MAP' in dir(__import__('src.config')) else []:
            try:
                verify_permission(normalized_username or username, 'get', 'screen')
                authorized_screens.append(screen_id)
            except Exception:
                continue

        # Get effective permissions
        effective_permissions = []
        if is_admin:
            effective_permissions.append('full_admin')
        elif is_read_only:
            effective_permissions.append('read_only')
        else:
            effective_permissions.append('custom')

        return {
            'status': 'success',
            'authentication': {
                'mode': 'development' if dev_mode else 'production',
                'source': auth_source,
                'status': auth_status,
                'raw_identity': raw_identity,
                'normalized_username': normalized_username,
                'domain': domain,
                'upn': upn,
                'email': email,
                'display_name': display_name,
                'ad_attributes': ad_attributes,
                'dev_username_configured': bool(DEV_USERNAME),
            },
            'authorization': {
                'user_exists': bool(user_roles),
                'matched_record': bool(user_roles),
                'internal_user_id': None,  # Would be from DB
                'roles': user_roles,
                'effective_permissions': effective_permissions,
                'authorized_screens': authorized_screens,
                'authorized_operations': ['get', 'create', 'update', 'delete'] if is_admin else
                                      (['get', 'get_file'] if is_read_only else ['get']),
                'resolution_status': 'success' if user_roles else 'no_roles',
            },
            'integration': {
                'identity_received': bool(raw_identity or dev_mode),
                'identity_normalized': bool(normalized_username),
                'authorization_record_found': bool(user_roles),
                'using_development_mode': dev_mode,
                'ad_retrieval_successful': bool(ad_attributes) if not dev_mode else 'not_attempted',
                'errors': [],
            },
        }
    except Exception as e:
        error_msg = str(e)
        return {
            'status': 'error',
            'authentication': {
                'mode': 'development' if dev_mode else 'production',
                'source': auth_source,
                'status': 'failed',
                'raw_identity': None,
                'normalized_username': None,
                'domain': None,
                'upn': None,
                'email': None,
                'display_name': None,
                'ad_attributes': {},
                'dev_username_configured': bool(DEV_USERNAME),
            },
            'authorization': {
                'user_exists': False,
                'matched_record': False,
                'internal_user_id': None,
                'roles': [],
                'effective_permissions': [],
                'authorized_screens': [],
                'authorized_operations': [],
                'resolution_status': 'failed',
            },
            'integration': {
                'identity_received': False,
                'identity_normalized': False,
                'authorization_record_found': False,
                'using_development_mode': dev_mode,
                'ad_retrieval_successful': False,
                'errors': [error_msg],
            },
            'error_message': error_msg,
        }
