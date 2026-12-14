import json
import shutil
from uuid import uuid4
from pathlib import Path
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import FileResponse
from src.config import FILES_PATH, TABLES
from src.services.auth import verify_permission, current_username, CONTENT_RESOURCES
from src.services.crud import db_fetch, db_create, db_update, db_delete
from src.db.database import LOCK, get_db_connection

router = APIRouter(prefix='/api/crud_files', tags=['Files CRUD'])


def record(file_uuid):
    # Only query uuid column if file_uuid is a valid UUID format
    is_valid_uuid = False
    try:
        from uuid import UUID
        UUID(file_uuid)
        is_valid_uuid = True
    except Exception:
        pass

    if is_valid_uuid:
        rows = db_fetch('documents', {'uuid': file_uuid})
        if rows:
            return rows[0]

    # Try finding by file_path
    rows = db_fetch('documents', {'file_path': file_uuid})
    if rows:
        return rows[0]

    # If the file physically exists in FILES_PATH, allow serving it
    p = safe_path(file_uuid)
    if p.is_file():
        return {'uuid': file_uuid, 'file_path': file_uuid}
    raise HTTPException(404, 'File not found')


def safe_path(value):
    if not value:
        raise HTTPException(404, 'File not found')
    path = (FILES_PATH / value).resolve()
    if not path.is_relative_to(FILES_PATH.resolve()):
        raise HTTPException(403, 'Invalid file path')
    return path


def validate_attachment_target(entity):
    if entity is not None and (not isinstance(entity, str) or entity not in CONTENT_RESOURCES):
        raise HTTPException(403, 'Permission denied')


def save(file):
    # Use only generated storage names and common document/image formats.
    ext = Path(file.filename or '').suffix.lower()
    signatures = {
        '.pdf': b'%PDF-', '.png': b'\x89PNG\r\n\x1a\n', '.jpg': b'\xff\xd8\xff',
        '.jpeg': b'\xff\xd8\xff', '.gif': b'GIF8', '.webp': b'RIFF',
        '.docx': b'PK\x03\x04', '.xlsx': b'PK\x03\x04', '.pptx': b'PK\x03\x04',
        '.doc': b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', '.xls': b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1',
        '.ppt': b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', '.txt': b'',
    }
    header = file.file.read(16)
    file.file.seek(0)
    if (ext not in signatures or not header or not header.startswith(signatures[ext])
            or (ext == '.webp' and header[8:12] != b'WEBP')):
        raise HTTPException(415, 'Unsupported attachment type')
    FILES_PATH.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex + Path(file.filename or '').suffix.lower()
    path = safe_path(name)
    try:
        with path.open('xb') as out:
            shutil.copyfileobj(file.file, out)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return name


def parse(metadata):
    if not metadata or metadata == '{}':
        return {}
    if isinstance(metadata, dict):
        payload = dict(metadata)
    else:
        try:
            payload = json.loads(metadata)
        except ValueError:
            raise HTTPException(400, 'Invalid metadata JSON')
    if not isinstance(payload, dict):
        raise HTTPException(400, 'Invalid metadata')
    payload.pop('file_path', None)
    return payload


@router.get('/{file_uuid}')
def get_file(file_uuid: str, request: Request, download: bool = False):
    verify_permission(current_username(request), 'get_file', 'documents')
    r = record(file_uuid)
    path = safe_path(r['file_path'])
    if not path.is_file():
        raise HTTPException(404, 'File not found')
    ext = path.suffix.lower()
    preview = not download and ext in ('.pdf', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.txt')
    media_types = {
        '.pdf': 'application/pdf',
        '.png': 'image/png',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.webp': 'image/webp',
        '.gif': 'image/gif',
        '.svg': 'image/svg+xml',
        '.txt': 'text/plain; charset=utf-8',
        '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        '.doc': 'application/msword',
        '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        '.ppt': 'application/vnd.ms-powerpoint',
        '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        '.xls': 'application/vnd.ms-excel',
    }
    media_type = media_types.get(ext)
    import urllib.parse
    raw_name = r.get('technical_title') or r.get('title') or path.name
    if '.' in path.name and '.' not in raw_name:
        raw_name += path.suffix
    encoded_name = urllib.parse.quote(raw_name)
    disposition = 'inline' if preview else 'attachment'
    headers = {
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': f"{disposition}; filename=\"{path.name}\"; filename*=UTF-8''{encoded_name}"
    }
    return FileResponse(
        path,
        media_type=media_type,
        content_disposition_type=disposition,
        headers=headers
    )


@router.post('')
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    metadata: str = Form(default='{}'),
    entity: str | None = Form(default=None),
    entity_uuid: str | None = Form(default=None),
    username: str | None = Form(default=None)
):
    user = current_username(request)
    verify_permission(user, 'post_file', 'documents')
    payload = parse(metadata)
    target_entity = entity or payload.pop('entity', None)
    target_entity_uuid = entity_uuid or payload.pop('entity_uuid', None)
    if target_entity in ('documents_torah', 'documents_hadracha', 'documents_segal', 'documents_tachkirim'):
        target_entity = 'documents'

    validate_attachment_target(target_entity)
    name = save(file)
    # If associated with an existing entity, update its file_path
    if target_entity and target_entity_uuid and target_entity in TABLES:
        with get_db_connection() as conn:
            cols = {c[0] for c in conn.execute(f'describe "{target_entity}"').fetchall()}
            if 'file_path' in cols:
                conn.execute(
                    f'update "{target_entity}" set file_path = ?, updated_at = current_timestamp where uuid = ? and deleted_at is null',
                    [name, target_entity_uuid]
                )
        return {'status': 'inserted', 'uuid': target_entity_uuid, 'file_path': name}

    # If entity is specified without entity_uuid (e.g. creating a new record in links,
    # commander_message, or documents via GenericTableManager):
    # Only store the file on disk and return file_path!
    # DO NOT create a document row now, because the form submission will call api.crud.create!
    if target_entity:
        return {'status': 'inserted', 'uuid': None, 'file_path': name, 'original_filename': file.filename or name}

    # Standalone upload with no entity specified: create document record
    stem_title = Path(file.filename or 'file').stem
    payload.setdefault('title', stem_title or 'Untitled')
    payload.setdefault('technical_title', file.filename or name)
    payload['file_path'] = name
    payload['username'] = user

    try:
        uid = db_create('documents', payload)
    except Exception:
        safe_path(name).unlink(missing_ok=True)
        raise

    return {'status': 'inserted', 'uuid': uid, 'file_path': name}


@router.patch('/{file_uuid}')
def update_file(
    file_uuid: str,
    request: Request,
    metadata: str = Form(default='{}'),
    entity: str | None = Form(default=None),
    entity_uuid: str | None = Form(default=None),
    file: UploadFile | None = File(None)
):
    user = current_username(request)
    verify_permission(user, 'patch_file', 'documents')
    payload = parse(metadata)
    target_entity = entity or payload.pop('entity', None)
    target_entity_uuid = entity_uuid or payload.pop('entity_uuid', None)
    if target_entity in ('documents_torah', 'documents_hadracha', 'documents_segal', 'documents_tachkirim'):
        target_entity = 'documents'

    validate_attachment_target(target_entity)
    with LOCK:
        r = record(file_uuid)
        name = save(file) if file else r.get('file_path')
        if file:
            payload['file_path'] = name

        if target_entity and target_entity_uuid and target_entity in TABLES and target_entity != 'documents':
            with get_db_connection() as conn:
                cols = {c[0] for c in conn.execute(f'describe "{target_entity}"').fetchall()}
                if 'file_path' in cols:
                    conn.execute(
                        f'update "{target_entity}" set file_path = ?, updated_at = current_timestamp where uuid = ? and deleted_at is null',
                        [name, target_entity_uuid]
                    )

        try:
            doc_uuid = r.get('uuid') or file_uuid
            if payload:
                db_update('documents', doc_uuid, payload, username=user)
        except Exception:
            if file and name != r.get('file_path'):
                safe_path(name).unlink(missing_ok=True)
            raise

    return {'status': 'updated', 'file_path': name}


@router.delete('/{file_uuid}')
def delete_file(file_uuid: str, request: Request):
    verify_permission(current_username(request), 'delete_file', 'documents')
    db_delete('documents', file_uuid)
    return {'status': 'deleted'}
