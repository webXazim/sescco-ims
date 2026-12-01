"""Bounded, fail-closed import undo journal. No deletion is ever supported."""
import hashlib
import json
from .security import WorkImportError

MAX_UNDO_BYTES = 12 * 1024 * 1024
RESTORE_FIELDS = frozenset({'title','description','unit','quantity','progress_percent','status',
                            'issues','remarks','last_import_batch_id','import_row_number','import_provenance'})


def fingerprint(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def make_journal(entries, *, created, global_child):
    if created or global_child or not entries:
        return {}
    journal = {'version': 1, 'entries': entries}
    return journal if len(json.dumps(journal, ensure_ascii=False).encode('utf-8')) <= MAX_UNDO_BYTES else {}


def validate_entry(entry, current):
    if (not isinstance(entry.get('before'), dict) or set(entry['before']) != RESTORE_FIELDS
            or entry.get('after') != fingerprint(current)):
        raise WorkImportError('A work has changed since import. Automatic reversal is unsafe.')
    return entry['before']
