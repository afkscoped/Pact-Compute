"""User directory, sign-in with MFA, API tokens, SSH keys and session management.

An administrator sees every account's profile, status, sign-in methods, MFA state, tokens, keys, sessions and
sign-in history. Passwords, TOTP seeds and token secrets are never shown: passwords and tokens are stored as
digests, TOTP seeds are sealed.
"""
import csv
import hashlib
import io
import re
import secrets
import time
from dataclasses import dataclass, field

from sqlalchemy import delete, desc, func, select

from ..db import Login, Member, Organization, sha
from ..security import password_digest, password_ok
from . import audit_chain, secrets_util
from .models import ApiToken, AuthEvent, Department, MfaFactor, ProjectMember, Project, SessionMeta, SshKey, UserProfile

SESSION_SECONDS = 8 * 3600
LOCK_AFTER = 5
LOCK_SECONDS = 15 * 60
STATUSES = ('invited', 'active', 'suspended', 'locked', 'deactivated')
ROLES = ('admin', 'operator', 'auditor', 'researcher', 'producer', 'consumer', 'reviewer', 'submitter')
SCOPES = ('read', 'workloads:write', 'allocations:write', 'verify', 'admin', 'agent')
USERNAME = re.compile(r'^[a-z][a-z0-9._-]{1,63}$')
_DUMMY = password_digest(secrets.token_hex(8))


class AuthError(Exception):
    def __init__(self, status, message, code='auth_failed'):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


@dataclass(frozen=True)
class Principal:
    id: str
    username: str
    org_id: str
    role: str
    via: str = 'session'  # session token
    scopes: tuple = field(default_factory=tuple)
    mfa: bool = False

    def can(self, scope):
        return self.via == 'session' or scope in self.scopes or ('admin' in self.scopes and scope != 'agent')


def profile(db, member):
    row = db.get(UserProfile, member.id)
    if not row:
        row = UserProfile(member_id=member.id, full_name=member.username, status='active')
        db.add(row)
        db.flush()
    return row


def event(db, kind, username, member_id=None, ip=None, ua=None, **details):
    db.add(AuthEvent(member_id=member_id, username=username, kind=kind, ip=ip, user_agent=(ua or '')[:300], details=details))


# ---------------------------------------------------------------- sign-in

def login(db, username, password, code=None, ip=None, ua=None, now=None):
    """Return (raw session token, member). Raises AuthError. Counts failures and locks the account after five."""
    now = now or time.time()
    member = db.scalar(select(Member).where(Member.username == username))
    if not password_ok(password, member.password if member else _DUMMY) or not member:
        if member:
            prof = profile(db, member)
            prof.failed_logins += 1
            if prof.failed_logins >= LOCK_AFTER:
                prof.locked_until = now + LOCK_SECONDS
                event(db, 'account_locked', username, member.id, ip, ua, failures=prof.failed_logins)
        event(db, 'login_failed', username, member.id if member else None, ip, ua, reason='password')
        raise AuthError(401, 'Incorrect username or password.')
    prof = profile(db, member)
    if prof.locked_until and prof.locked_until > now:
        event(db, 'login_blocked', username, member.id, ip, ua, reason='locked')
        raise AuthError(423, f'Account locked after repeated failures. Try again in {int((prof.locked_until - now) // 60) + 1} min.', 'locked')
    if prof.status in ('suspended', 'deactivated'):
        event(db, 'login_blocked', username, member.id, ip, ua, reason=prof.status)
        raise AuthError(403, f'This account is {prof.status}. Contact an administrator.', prof.status)
    factor = db.get(MfaFactor, member.id)
    mfa = False
    if factor and factor.enabled:
        if not code:
            raise AuthError(401, 'Enter the 6-digit code from your authenticator app.', 'mfa_required')
        if not _second_factor(db, factor, code, now):
            event(db, 'mfa_failed', username, member.id, ip, ua)
            prof.failed_logins += 1
            raise AuthError(401, 'The authentication code is not valid.', 'mfa_invalid')
        mfa = True
    elif member.role == 'admin' and _org_requires_admin_mfa(db, member.org_id):
        event(db, 'login_blocked', username, member.id, ip, ua, reason='admin_mfa_required')
        raise AuthError(403, 'Administrators must enrol MFA. Ask another administrator to issue an enrolment.', 'mfa_enrolment_required')
    prof.failed_logins, prof.locked_until = 0, None
    if prof.status == 'locked':
        prof.status = 'active'
    prof.last_login_at, prof.last_login_ip, prof.last_user_agent = now, ip, (ua or '')[:300]
    token = secrets.token_urlsafe(32)
    db.add(Login(digest=sha(token), member_id=member.id, expires=now + SESSION_SECONDS))
    db.add(SessionMeta(digest=sha(token), member_id=member.id, created_at=now, last_seen=now, ip=ip,
                       user_agent=(ua or '')[:300], mfa_passed=mfa))
    event(db, 'login_ok', username, member.id, ip, ua, mfa=mfa)
    return token, member


def _org_requires_admin_mfa(db, org_id):
    from .models import Setting
    row = db.scalar(select(Setting).where(Setting.org_id == org_id, Setting.key == 'security'))
    return bool(row and row.value.get('admin_mfa_required'))


def _second_factor(db, factor, code, now):
    secret = secrets_util.unseal(factor.sealed_secret)
    counter = secrets_util.totp_verify(secret, code, factor.last_counter, at=now)
    if counter is not None:
        factor.last_counter = counter
        return True
    digest = hashlib.sha256(code.strip().encode()).hexdigest()
    if digest in (factor.recovery_codes or []):
        factor.recovery_codes = [c for c in factor.recovery_codes if c != digest]
        return True
    return False


def session_principal(db, raw, touch=True):
    if not raw:
        return None
    login_row = db.get(Login, sha(raw))
    if not login_row or login_row.expires <= time.time():
        return None
    meta = db.get(SessionMeta, sha(raw))
    if meta and meta.revoked_at:
        return None
    member = db.get(Member, login_row.member_id)
    prof = db.get(UserProfile, member.id)
    if prof and prof.status in ('suspended', 'deactivated'):
        return None
    if meta and touch and time.time() - meta.last_seen > 60:
        meta.last_seen = time.time()
    return Principal(member.id, member.username, member.org_id, member.role, 'session', (), bool(meta and meta.mfa_passed))


def token_principal(db, raw, ip=None, touch=True):
    if not raw or not raw.startswith('pact_'):
        return None
    row = db.scalar(select(ApiToken).where(ApiToken.digest == hashlib.sha256(raw.encode()).hexdigest()))
    now = time.time()
    if not row or row.revoked_at or (row.expires_at and row.expires_at < now):
        return None
    member = db.get(Member, row.member_id)
    prof = db.get(UserProfile, member.id)
    if prof and prof.status in ('suspended', 'deactivated'):
        return None
    if touch and (not row.last_used_at or now - row.last_used_at > 30):
        row.last_used_at, row.last_used_ip = now, ip
    return Principal(member.id, member.username, row.org_id, member.role, 'token', tuple(row.scopes), False)


def logout(db, raw):
    digest = sha(raw)
    db.execute(delete(Login).where(Login.digest == digest))
    meta = db.get(SessionMeta, digest)
    if meta:
        meta.revoked_at = time.time()


# ---------------------------------------------------------------- MFA

def mfa_begin(db, member):
    secret = secrets_util.new_totp_secret()
    factor = db.get(MfaFactor, member.id)
    if factor and factor.enabled:
        raise AuthError(409, 'MFA is already enabled. Disable or reset it first.', 'mfa_exists')
    if not factor:
        factor = MfaFactor(member_id=member.id)
        db.add(factor)
    factor.sealed_secret, factor.enabled, factor.created_at, factor.last_counter = secrets_util.seal(secret), False, time.time(), 0
    return {'secret': secret, 'otpauth_uri': secrets_util.otpauth_uri(secret, member.username)}


def mfa_confirm(db, member, code):
    factor = db.get(MfaFactor, member.id)
    if not factor or factor.enabled:
        raise AuthError(409, 'Start MFA enrolment first.', 'mfa_not_started')
    secret = secrets_util.unseal(factor.sealed_secret)
    counter = secrets_util.totp_verify(secret, code, 0)
    if counter is None:
        raise AuthError(400, 'That code does not match. Check the clock on your phone and try the next code.', 'mfa_invalid')
    codes, digests = secrets_util.recovery_codes()
    factor.enabled, factor.confirmed_at, factor.last_counter, factor.recovery_codes = True, time.time(), counter, digests
    event(db, 'mfa_enrolled', member.username, member.id)
    return {'recovery_codes': codes}


def mfa_reset(db, actor, member_id):
    member = db.get(Member, member_id)
    if not member or member.org_id != actor.org_id:
        raise AuthError(404, 'User not found.', 'not_found')
    db.execute(delete(MfaFactor).where(MfaFactor.member_id == member_id))
    event(db, 'mfa_reset', member.username, member.id, by=actor.username)
    audit_chain.append(db, member.org_id, actor, 'user.mfa_reset', 'member', member_id)


# ---------------------------------------------------------------- tokens and keys

def create_token(db, principal, name, scopes, days=None):
    bad = [s for s in scopes if s not in SCOPES]
    if bad:
        raise AuthError(400, f'Unknown scopes: {", ".join(bad)}. Allowed: {", ".join(SCOPES)}.', 'bad_scope')
    if 'admin' in scopes and principal.role != 'admin':
        raise AuthError(403, 'Only administrators can create admin-scoped tokens.', 'forbidden')
    if principal.role != 'admin' and any(s != 'read' for s in scopes):
        # The command line and scripted write access are for administrators (teachers' requirement, 17 Dec 2026).
        # Everyone else submits, verifies and manages work in the web console; read-only tokens stay available for
        # dashboards such as Prometheus.
        raise AuthError(403, 'Command-line and API write access is for administrators. Use the web console to submit, '
                             'verify and manage work; other roles may create read-only tokens (for example for Prometheus).',
                        'cli_admin_only')
    raw, prefix, digest = secrets_util.new_api_token()
    row = ApiToken(member_id=principal.id, org_id=principal.org_id, name=name, prefix=prefix, digest=digest, scopes=list(scopes),
                   expires_at=time.time() + days * 86400 if days else None)
    db.add(row)
    db.flush()
    event(db, 'token_created', principal.username, principal.id, name=name, scopes=list(scopes))
    return {**token_view(row), 'token': raw}


def token_view(row):
    return {'id': row.id, 'name': row.name, 'prefix': row.prefix, 'scopes': row.scopes, 'created_at': row.created_at,
            'expires_at': row.expires_at, 'last_used_at': row.last_used_at, 'last_used_ip': row.last_used_ip,
            'revoked': bool(row.revoked_at)}


def revoke_token(db, actor, token_id, member_id=None):
    row = db.get(ApiToken, token_id)
    owner = db.get(Member, row.member_id) if row else None
    if not row or not owner or owner.org_id != actor.org_id or (member_id and row.member_id != member_id):
        raise AuthError(404, 'Token not found.', 'not_found')
    row.revoked_at = time.time()
    event(db, 'token_revoked', actor.username, row.member_id, name=row.name)


def add_ssh_key(db, principal, name, public_key):
    try:
        fingerprint = secrets_util.ssh_fingerprint(public_key)
    except ValueError as error:
        raise AuthError(400, str(error), 'bad_key') from error
    if db.scalar(select(SshKey).where(SshKey.fingerprint == fingerprint)):
        raise AuthError(409, 'This key is already registered.', 'duplicate')
    row = SshKey(member_id=principal.id, name=name, public_key=public_key.strip(), fingerprint=fingerprint)
    db.add(row)
    db.flush()
    event(db, 'ssh_key_added', principal.username, principal.id, fingerprint=fingerprint)
    return {'id': row.id, 'name': name, 'fingerprint': fingerprint, 'created_at': row.created_at}


# ---------------------------------------------------------------- administration

def create_user(db, actor, username, role, full_name='', email=None, department_id=None, project_ids=(), password=None,
                external_id=None, phone=None):
    if not USERNAME.match(username):
        raise AuthError(400, 'Usernames are 2-64 characters: lowercase letters, digits, dot, dash or underscore, starting with a letter.', 'bad_username')
    if role not in ROLES:
        raise AuthError(400, f'Role must be one of {", ".join(ROLES)}.', 'bad_role')
    if db.scalar(select(Member.id).where(Member.username == username)):
        raise AuthError(409, 'This username is already taken.', 'duplicate')
    temporary = password or secrets.token_urlsafe(12)
    member = Member(org_id=actor.org_id, username=username, password=password_digest(temporary), role=role)
    db.add(member)
    db.flush()
    db.add(UserProfile(member_id=member.id, full_name=full_name or username, email=email, department_id=department_id,
                       status='active', created_by=actor.id, external_id=external_id, phone=phone, password_changed_at=None))
    for project_id in project_ids:
        if db.get(Project, project_id):
            db.add(ProjectMember(project_id=project_id, member_id=member.id, role='member'))
    audit_chain.append(db, actor.org_id, actor, 'user.create', 'member', member.id, username=username, role=role)
    event(db, 'account_created', username, member.id, by=actor.username)
    return member, (None if password else temporary)


def import_csv(db, actor, text):
    """Bulk create from CSV with header username,full_name,email,role[,department]. Returns created and errors."""
    created, errors = [], []
    departments = {d.slug: d.id for d in db.scalars(select(Department).where(Department.org_id == actor.org_id))}
    for line, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        try:
            member, temporary = create_user(db, actor, (row.get('username') or '').strip(), (row.get('role') or 'consumer').strip(),
                                            (row.get('full_name') or '').strip(), (row.get('email') or '').strip() or None,
                                            departments.get((row.get('department') or '').strip()))
            created.append({'username': member.username, 'temporary_password': temporary})
        except AuthError as error:
            errors.append({'line': line, 'error': error.message})
    return {'created': created, 'errors': errors}


def set_status(db, actor, member_id, status, reason=''):
    if status not in STATUSES:
        raise AuthError(400, 'Unknown status.', 'bad_status')
    member = db.get(Member, member_id)
    if not member or member.org_id != actor.org_id:
        raise AuthError(404, 'User not found.', 'not_found')
    if member.id == actor.id and status != 'active':
        raise AuthError(400, 'You cannot suspend or deactivate your own account.', 'self')
    prof = profile(db, member)
    old, prof.status = prof.status, status
    if status in ('suspended', 'deactivated'):
        revoke_sessions(db, member.id)
        for token in db.scalars(select(ApiToken).where(ApiToken.member_id == member.id, ApiToken.revoked_at.is_(None))):
            token.revoked_at = time.time()
    if status == 'active':
        prof.failed_logins, prof.locked_until = 0, None
    audit_chain.append(db, actor.org_id, actor, f'user.{status}', 'member', member.id, previous=old, reason=reason)
    event(db, f'status_{status}', member.username, member.id, by=actor.username, reason=reason)
    return prof


def revoke_sessions(db, member_id, except_digest=None):
    now, count = time.time(), 0
    for meta in db.scalars(select(SessionMeta).where(SessionMeta.member_id == member_id, SessionMeta.revoked_at.is_(None))):
        if meta.digest != except_digest:
            meta.revoked_at = now
            count += 1
    stmt = delete(Login).where(Login.member_id == member_id)
    if except_digest:
        stmt = stmt.where(Login.digest != except_digest)
    db.execute(stmt)
    return count


def reset_password(db, actor, member_id):
    member = db.get(Member, member_id)
    if not member or member.org_id != actor.org_id:
        raise AuthError(404, 'User not found.', 'not_found')
    temporary = secrets.token_urlsafe(12)
    member.password = password_digest(temporary)
    profile(db, member).password_changed_at = time.time()
    revoke_sessions(db, member.id)
    audit_chain.append(db, actor.org_id, actor, 'user.password_reset', 'member', member.id)
    event(db, 'password_reset', member.username, member.id, by=actor.username)
    return temporary


def change_password(db, principal, current, new):
    member = db.get(Member, principal.id)
    if not password_ok(current, member.password):
        raise AuthError(400, 'Current password is not correct.', 'bad_password')
    if len(new) < 12:
        raise AuthError(400, 'Use at least 12 characters.', 'weak_password')
    member.password = password_digest(new)
    profile(db, member).password_changed_at = time.time()
    event(db, 'password_changed', member.username, member.id)


def set_role(db, actor, member_id, role):
    if role not in ROLES:
        raise AuthError(400, 'Unknown role.', 'bad_role')
    member = db.get(Member, member_id)
    if not member or member.org_id != actor.org_id:
        raise AuthError(404, 'User not found.', 'not_found')
    if member.id == actor.id:
        raise AuthError(400, 'You cannot change your own role; ask another administrator.', 'self')
    old, member.role = member.role, role
    audit_chain.append(db, actor.org_id, actor, 'user.role', 'member', member.id, previous=old, role=role)


def user_summary(db, member, prof=None):
    prof = prof or profile(db, member)
    factor = db.get(MfaFactor, member.id)
    return {'id': member.id, 'username': member.username, 'role': member.role, 'full_name': prof.full_name, 'email': prof.email,
            'email_verified': prof.email_verified, 'status': prof.status, 'department_id': prof.department_id,
            'mfa': bool(factor and factor.enabled), 'last_login_at': prof.last_login_at, 'last_login_ip': prof.last_login_ip,
            'failed_logins': prof.failed_logins, 'locked_until': prof.locked_until, 'created_at': prof.created_at,
            'verified_person': prof.verified_person}


def directory(db, org_id, query=None, status=None):
    stmt = select(Member).where(Member.org_id == org_id).order_by(Member.username)
    if query:
        stmt = stmt.where(Member.username.ilike(f'%{query}%'))
    out = []
    for member in db.scalars(stmt):
        summary = user_summary(db, member)
        if status and summary['status'] != status:
            continue
        out.append(summary)
    return out


def user_detail(db, org_id, member_id):
    member = db.get(Member, member_id)
    if not member or member.org_id != org_id:
        raise AuthError(404, 'User not found.', 'not_found')
    prof = profile(db, member)
    factor = db.get(MfaFactor, member.id)
    now = time.time()
    sessions = []
    for meta in db.scalars(select(SessionMeta).where(SessionMeta.member_id == member.id).order_by(desc(SessionMeta.last_seen)).limit(20)):
        live = db.get(Login, meta.digest)
        sessions.append({'id': meta.digest[:12], 'created_at': meta.created_at, 'last_seen': meta.last_seen, 'ip': meta.ip,
                         'user_agent': meta.user_agent, 'mfa': meta.mfa_passed,
                         'active': bool(live and live.expires > now and not meta.revoked_at)})
    projects = [{'id': p.id, 'slug': p.slug, 'name': p.name, 'role': pm.role}
                for pm, p in db.execute(select(ProjectMember, Project).join(Project, Project.id == ProjectMember.project_id)
                                        .where(ProjectMember.member_id == member.id))]
    return {
        **user_summary(db, member, prof),
        'phone': prof.phone, 'external_id': prof.external_id, 'created_by': prof.created_by,
        'password_changed_at': prof.password_changed_at, 'last_user_agent': prof.last_user_agent,
        'organization': db.get(Organization, member.org_id).name,
        'sign_in_methods': ['password'] + (['totp'] if factor and factor.enabled else []),
        'mfa_detail': {'enabled': bool(factor and factor.enabled), 'enrolled_at': factor.confirmed_at if factor else None,
                       'recovery_codes_left': len(factor.recovery_codes or []) if factor else 0},
        'sessions': sessions,
        'tokens': [token_view(t) for t in db.scalars(select(ApiToken).where(ApiToken.member_id == member.id).order_by(desc(ApiToken.created_at)))],
        'ssh_keys': [{'id': k.id, 'name': k.name, 'fingerprint': k.fingerprint, 'created_at': k.created_at}
                     for k in db.scalars(select(SshKey).where(SshKey.member_id == member.id))],
        'projects': projects,
        'auth_events': [{'kind': e.kind, 'at': e.at, 'ip': e.ip, 'user_agent': e.user_agent, 'details': e.details}
                        for e in db.scalars(select(AuthEvent).where(AuthEvent.member_id == member.id).order_by(desc(AuthEvent.at)).limit(50))],
        'failed_logins_24h': db.scalar(select(func.count()).select_from(AuthEvent).where(
            AuthEvent.member_id == member.id, AuthEvent.kind == 'login_failed', AuthEvent.at > now - 86400)),
    }
