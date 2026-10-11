"""Audit observed replica boot streams; never fabricate missing terminals."""
from scripts.validate_contracts import require, validate_document


def audit_replica_stream(records, run_id, replica_id):
    boots, requests = {}, set()
    for row in records:
        lifecycle = row.get('kind') == 'replica_lifecycle'
        validate_document('replica-lifecycle' if lifecycle else 'replica-event', row)
        require(row['run_id'] == run_id and row['replica_id'] == replica_id, 'foreign replica stream')
        require('boot_id' in row, 'legacy physical row has no boot domain')
        key = row['boot_id']
        if lifecycle and row['phase'] == 'boot':
            require(key not in boots, 'duplicate boot marker')
            boots[key] = dict(start=row, end=None, sequences=set(), last_end=0)
            continue
        require(key in boots, 'terminal/shutdown without boot marker')
        b = boots[key]
        require(b['end'] is None, 'records after boot shutdown')
        if lifecycle:
            require(row['origin_utc'] == b['start']['origin_utc'] and row['offset_ns'] >= b['last_end'], 'shutdown origin/order mismatch')
            require(row['terminal_count'] >= max(b['sequences'], default=0), 'shutdown count precedes observed sequence')
            b['end'] = row
        else:
            require('terminal_sequence' in row and row['terminal_sequence'] not in b['sequences'], 'missing/duplicate terminal sequence')
            require(row['request_id'] not in requests, 'duplicate request across boots')
            requests.add(row['request_id'])
            b['sequences'].add(row['terminal_sequence'])
            b['last_end'] = max(b['last_end'], row['end_offset_ns'])
    require(boots, 'missing boot stream')
    reports = []
    for key, b in boots.items():
        seq, end = b['sequences'], b['end']
        internal_gaps = max(seq, default=0)-len(seq)
        reasons = []
        if internal_gaps: reasons.append('sequence_gap')
        if end is None:
            reasons.append('missing_shutdown')
            tail = missing = None
        else:
            tail = end['terminal_count']-max(seq, default=0)
            missing = end['terminal_count']-len(seq)
            if missing: reasons.append('terminal_count_mismatch')
            if end['dropped'] or end['write_errors']: reasons.append('writer_loss')
        reports.append(dict(boot_id=key, physical_complete=not reasons,
                            terminal_events_observed=len(seq), known_sequence_gap_count=internal_gaps,
                            tail_loss_count=tail, missing_terminal_count=missing, closed_gracefully=end is not None,
                            dropped=None if end is None else end['dropped'],
                            write_errors=None if end is None else end['write_errors'], reasons=reasons))
    return dict(schema_version=1, protocol_version=2, kind='replica_observation_audit',
                run_id=run_id, replica_id=replica_id, boots=reports,
                physical_complete=all(b['physical_complete'] for b in reports))
