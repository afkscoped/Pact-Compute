"""Organisation tree (departments and projects), their KAI queues, and project membership.

Each department is a parent queue `dept-<slug>`; each project is a leaf queue `proj-<slug>`. Grants add leaf
queues `grant-<id>` under the project's department (see allocation.py). The Kubernetes backend mirrors these rows
into `scheduling.run.ai/v2` Queue objects.
"""
import re

from sqlalchemy import select

from ..db import Member
from . import audit_chain
from .models import Department, Project, ProjectMember, Queue

SLUG = re.compile(r'^[a-z][a-z0-9-]{1,38}[a-z0-9]$')


class OrgError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _slug(value):
    if not SLUG.match(value or ''):
        raise OrgError(400, 'Use 3-40 lowercase letters, digits or dashes, starting with a letter (it becomes a Kubernetes name).')
    return value


def create_department(db, actor, slug, name, quota=-1.0, limit=-1.0, admin_member_id=None):
    _slug(slug)
    if db.scalar(select(Department).where(Department.org_id == actor.org_id, Department.slug == slug)):
        raise OrgError(409, 'A department with this short name exists.')
    dept = Department(org_id=actor.org_id, slug=slug, name=name, admin_member_id=admin_member_id)
    db.add(dept)
    db.flush()
    db.add(Queue(org_id=actor.org_id, name=f'dept-{slug}', kind='department', department_id=dept.id,
                 gpu_quota=quota, gpu_limit=limit, over_quota_weight=1))
    audit_chain.append(db, actor.org_id, actor, 'department.create', 'department', dept.id, slug=slug, quota=quota, limit=limit)
    db.flush()
    return dept


def department_queue(db, department_id):
    return db.scalar(select(Queue).where(Queue.department_id == department_id, Queue.kind == 'department'))


def project_queue(db, project_id):
    return db.scalar(select(Queue).where(Queue.project_id == project_id, Queue.kind == 'project'))


def create_project(db, actor, department_id, slug, name, quota=0.0, limit=-1.0, weight=1.0, priority=0, lead_member_id=None,
                   pool=None, trusted=False):
    _slug(slug)
    dept = db.get(Department, department_id)
    if not dept or dept.org_id != actor.org_id:
        raise OrgError(404, 'Department not found.')
    if db.scalar(select(Project).where(Project.org_id == actor.org_id, Project.slug == slug)):
        raise OrgError(409, 'A project with this short name exists.')
    _check_quota(quota, limit)
    project = Project(org_id=actor.org_id, department_id=dept.id, slug=slug, name=name, lead_member_id=lead_member_id, trusted=trusted)
    db.add(project)
    db.flush()
    parent = department_queue(db, dept.id)
    db.add(Queue(org_id=actor.org_id, name=f'proj-{slug}', kind='project', parent_id=parent.id, department_id=dept.id,
                 project_id=project.id, gpu_quota=quota, gpu_limit=limit, over_quota_weight=weight, priority=priority, pool=pool))
    if lead_member_id:
        db.add(ProjectMember(project_id=project.id, member_id=lead_member_id, role='lead'))
    audit_chain.append(db, actor.org_id, actor, 'project.create', 'project', project.id, slug=slug, quota=quota, limit=limit, weight=weight)
    db.flush()
    return project


def _check_quota(quota, limit):
    if quota < -1 or limit < -1:
        raise OrgError(400, 'Quota and limit must be -1 (unlimited) or zero or more GPUs.')
    if limit >= 0 and quota > limit:
        raise OrgError(400, 'The guaranteed quota cannot be above the hard limit.')


def set_quota(db, actor, project_id, quota=None, limit=None, weight=None, priority=None, pool=None):
    queue = project_queue(db, project_id)
    if not queue or queue.org_id != actor.org_id:
        raise OrgError(404, 'Project not found.')
    new_quota = queue.gpu_quota if quota is None else quota
    new_limit = queue.gpu_limit if limit is None else limit
    _check_quota(new_quota, new_limit)
    before = {'quota': queue.gpu_quota, 'limit': queue.gpu_limit, 'weight': queue.over_quota_weight, 'priority': queue.priority}
    queue.gpu_quota, queue.gpu_limit = new_quota, new_limit
    if weight is not None:
        queue.over_quota_weight = weight
    if priority is not None:
        queue.priority = priority
    if pool is not None:
        queue.pool = pool or None
    queue.synced_at = None
    audit_chain.append(db, actor.org_id, actor, 'project.quota', 'project', project_id, before=before,
                       after={'quota': queue.gpu_quota, 'limit': queue.gpu_limit, 'weight': queue.over_quota_weight, 'priority': queue.priority})
    return queue


def set_department_quota(db, actor, department_id, quota, limit):
    queue = department_queue(db, department_id)
    if not queue or queue.org_id != actor.org_id:
        raise OrgError(404, 'Department not found.')
    _check_quota(quota, limit)
    queue.gpu_quota, queue.gpu_limit, queue.synced_at = quota, limit, None
    audit_chain.append(db, actor.org_id, actor, 'department.quota', 'department', department_id, quota=quota, limit=limit)
    return queue


def add_member(db, actor, project_id, member_id, role='member'):
    project = db.get(Project, project_id)
    member = db.get(Member, member_id)
    if not project or not member or project.org_id != actor.org_id or member.org_id != actor.org_id:
        raise OrgError(404, 'Project or user not found.')
    if role not in ('lead', 'member', 'viewer'):
        raise OrgError(400, 'Role must be lead, member or viewer.')
    row = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.member_id == member_id))
    if row:
        row.role = role
    else:
        db.add(ProjectMember(project_id=project_id, member_id=member_id, role=role))
    audit_chain.append(db, actor.org_id, actor, 'project.member', 'project', project_id, member=member.username, role=role)


def remove_member(db, actor, project_id, member_id):
    row = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.member_id == member_id))
    if row:
        db.delete(row)
        audit_chain.append(db, actor.org_id, actor, 'project.member_removed', 'project', project_id, member_id=member_id)


def membership(db, member_id, project_id):
    row = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.member_id == member_id))
    return row.role if row else None


def can_manage_project(db, principal, project):
    if principal.role == 'admin':
        return True
    if membership(db, principal.id, project.id) == 'lead':
        return True
    dept = db.get(Department, project.department_id)
    return bool(dept and dept.admin_member_id == principal.id)


def my_projects(db, principal):
    if principal.role in ('admin', 'operator', 'auditor'):
        rows = db.scalars(select(Project).where(Project.org_id == principal.org_id).order_by(Project.slug))
        return list(rows)
    return list(db.scalars(select(Project).join(ProjectMember, ProjectMember.project_id == Project.id)
                           .where(ProjectMember.member_id == principal.id).order_by(Project.slug)))


def tree(db, org_id, usage=None):
    """Departments with their projects, quotas and live GPU usage (units)."""
    usage = usage or {}
    queues = {q.id: q for q in db.scalars(select(Queue).where(Queue.org_id == org_id))}
    members = {}
    for pm in db.scalars(select(ProjectMember)):
        members.setdefault(pm.project_id, []).append(pm)
    names = {m.id: m.username for m in db.scalars(select(Member).where(Member.org_id == org_id))}
    out = []
    for dept in db.scalars(select(Department).where(Department.org_id == org_id).order_by(Department.slug)):
        dq = next((q for q in queues.values() if q.kind == 'department' and q.department_id == dept.id), None)
        projects = []
        for project in db.scalars(select(Project).where(Project.department_id == dept.id).order_by(Project.slug)):
            pq = next((q for q in queues.values() if q.kind == 'project' and q.project_id == project.id), None)
            projects.append({'id': project.id, 'slug': project.slug, 'name': project.name, 'trusted': project.trusted,
                             'queue': queue_view(pq, usage), 'members': [{'member_id': pm.member_id, 'username': names.get(pm.member_id), 'role': pm.role}
                                                                       for pm in members.get(project.id, [])],
                             'grants': [queue_view(q, usage) for q in queues.values() if q.kind == 'grant' and q.project_id == project.id and q.active]})
        out.append({'id': dept.id, 'slug': dept.slug, 'name': dept.name, 'admin': names.get(dept.admin_member_id),
                    'queue': queue_view(dq, usage), 'projects': projects})
    return out


def queue_view(q, usage=None):
    if not q:
        return None
    return {'id': q.id, 'name': q.name, 'kind': q.kind, 'quota': q.gpu_quota, 'limit': q.gpu_limit, 'weight': q.over_quota_weight,
            'priority': q.priority, 'pool': q.pool, 'active': q.active, 'used': round((usage or {}).get(q.name, 0.0), 3),
            'synced_at': q.synced_at, 'sync_error': q.sync_error}
