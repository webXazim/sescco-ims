"""Shared, framework-independent XLSX intake boundary for Pulse imports."""
import io
import zipfile
from pathlib import PurePosixPath

from defusedxml.ElementTree import fromstring

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_MEMBERS = 2000
MAX_SHEETS = 100


class WorkImportError(Exception):
    """Safe, user-visible file/preview problem."""


def read_xlsx(upload):
    filename = str(getattr(upload, 'name', '') or '').replace('\\', '/').split('/')[-1]
    if not filename.lower().endswith('.xlsx'):
        raise WorkImportError('Upload an .xlsx Excel workbook (not .xls, .xlsm, CSV or ZIP).')
    raw = upload.read(MAX_UPLOAD_BYTES + 1)
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise WorkImportError('The Excel workbook must be nonempty and no larger than 8 MB.')
    validate_package(raw)
    return filename[:255], raw


def validate_package(raw):
    """Reject dangerous package structure before handing it to openpyxl.

    Internal hyperlinks/drawings are allowed; external relationships, embedded
    objects, active content and XML entity/DTD declarations are not.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
                raise WorkImportError('Workbook expands beyond the import safety limit.')
            seen = set()
            for info in infos:
                name = info.filename
                key = name.casefold()
                if (not name or name.startswith('/') or '\\' in name or ':' in name
                        or '..' in PurePosixPath(name).parts or key in seen):
                    raise WorkImportError('Workbook contains unsafe or duplicate package paths.')
                seen.add(key)
                if info.flag_bits & 1:
                    raise WorkImportError('Encrypted Excel files cannot be imported.')
                if (key.startswith(('xl/activex/', 'xl/embeddings/', 'xl/externallinks/', 'xl/macrosheets/'))
                        or 'vbaproject' in key or key.endswith('.bin')):
                    raise WorkImportError('Workbook contains unsupported active or embedded content.')
            if not {'[content_types].xml', '_rels/.rels', 'xl/workbook.xml'}.issubset(seen):
                raise WorkImportError('This file is not a valid .xlsx workbook.')
            if sum(k.startswith('xl/worksheets/') and '/_rels/' not in k and k.endswith('.xml') for k in seen) > MAX_SHEETS:
                raise WorkImportError('Workbook contains too many worksheets.')
            for info in infos:
                key = info.filename.casefold()
                if not key.endswith(('.xml', '.rels')):
                    continue
                root = fromstring(archive.read(info), forbid_dtd=True, forbid_entities=True, forbid_external=True)
                if key == '[content_types].xml':
                    for part in root:
                        content = part.attrib.get('ContentType', '').casefold()
                        if any(s in content for s in ('macroenabled', 'vbaproject', 'activex', 'oleobject', 'macrosheet')):
                            raise WorkImportError('Workbook contains unsupported active or embedded content.')
                if key.endswith('.rels'):
                    for rel in root:
                        if rel.attrib.get('TargetMode', '').casefold() == 'external':
                            raise WorkImportError('External workbook relationships are not accepted. Remove external links and retry.')
    except WorkImportError:
        raise
    except Exception as exc:
        raise WorkImportError('The workbook cannot be read. Save a new, valid .xlsx file and retry.') from exc
