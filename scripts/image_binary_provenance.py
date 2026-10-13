"""Read-only bounded image export decoding and observed Go binary metadata."""
import gzip
import hashlib
import io
import json
import re
import tarfile
import argparse
from pathlib import Path
import os
import shutil
import sys
from datetime import datetime, timezone

from scripts.build_provenance import ProvenanceError, bounded_command, bounded_document, retain_stream, save_document
from scripts.artifact_retention import load_document, source_file

MAX_ARCHIVE = 72 << 20
MAX_EXPANDED = 64 << 20
MAX_BINARY = 16 << 20
MAX_JSON = 2 << 20
TARGETS = ('router', 'replica', 'clock-relay')
INDEX = 'application/vnd.oci.image.index.v1+json'
MANIFEST = 'application/vnd.oci.image.manifest.v1+json'
CONFIG = 'application/vnd.oci.image.config.v1+json'
LAYER = 'application/vnd.oci.image.layer.v1.tar'


class BinaryProvenanceError(ProvenanceError):
    pass


def require(value, reason):
    if not value: raise BinaryProvenanceError(reason)


def sha(data): return 'sha256:'+hashlib.sha256(data).hexdigest()


def document(raw):
    require(len(raw) <= MAX_JSON, 'image JSON exceeds bound')
    # The bounded JSON parser is independent of schema dependencies.
    depth, quoted, escape = 0, False, False
    text = raw.decode('utf-8')
    for char in text:
        if quoted:
            if escape: escape = False
            elif char == '\\': escape = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char in '[{':
            depth += 1; require(depth <= 128, 'image JSON nesting bound')
        elif char in ']}': depth -= 1
    return load_document(text)


def canonical_path(name, directory=False):
    if name.startswith('./'): name = name[2:]
    if directory: name = name.rstrip('/')
    if name in ('', '.') and directory: return ''
    require(isinstance(name, str) and 0 < len(name) <= 4096 and not name.startswith('/') and
            '\\' not in name and '\x00' not in name and all(p not in ('', '.', '..') for p in name.split('/')), 'unsafe image archive path')
    return name


def preflight_tar(raw, budget):
    offset = 0
    while offset + 512 <= len(raw):
        header = raw[offset:offset+512]
        if header == b'\0'*512: break
        budget['headers'] += 1
        require(budget['headers'] <= budget['limit'], 'image tar header bound exceeded')
        info = tarfile.TarInfo.frombuf(header, 'utf-8', 'strict')
        require(info.size >= 0 and info.type != tarfile.GNUTYPE_SPARSE, 'unsupported image sparse member')
        if info.type in (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK):
            require(info.size <= MAX_JSON, 'image tar extended metadata exceeds bound')
        offset += 512 + ((info.size + 511)//512)*512
        require(offset <= len(raw), 'truncated image tar body')


def tar_members(raw, budget):
    preflight_tar(raw, budget)
    archive = tarfile.open(fileobj=io.BytesIO(raw), mode='r:')
    records = {}
    try:
        for member in archive:
            name = canonical_path(member.name, member.isdir())
            require(name not in records and not member.issparse(), 'duplicate/sparse image archive member')
            require(0 <= member.size <= len(raw), 'image archive member size exceeds extent')
            records[name] = member
        return archive, records
    except BaseException:
        archive.close(); raise


def read_member(archive, members, name, limit):
    require(name in members and members[name].isfile() and members[name].size <= limit, 'missing/nonregular/oversized image member')
    source = archive.extractfile(members[name])
    require(source is not None, 'missing image member bytes')
    raw = source.read(limit+1)
    require(len(raw) == members[name].size and len(raw) <= limit, 'image member length mismatch')
    return raw


def verify_buildinfo(value, role, requested_go):
    require(role in TARGETS and value['GoVersion'] == 'go'+requested_go and
            value['Path'] == 'github.com/hedw1qqq/adaptive-request-routing/cmd/'+role and
            value['Main']['Path'] == 'github.com/hedw1qqq/adaptive-request-routing', 'binary compiler/module mismatch')
    settings = {}
    for setting in value['Settings']:
        require(setting['Key'] not in settings, 'duplicate binary build setting')
        settings[setting['Key']] = setting['Value']
    expected = {'-buildmode':'exe', '-compiler':'gc', '-trimpath':'true', 'CGO_ENABLED':'0', 'GOOS':'linux', 'GOARCH':'amd64'}
    require(all(settings.get(k) == v for k,v in expected.items()), 'binary build settings mismatch')
    return value


def parse_image_export(raw, inspection, *, max_archive_bytes=MAX_ARCHIVE, max_uncompressed_bytes=MAX_EXPANDED, max_members=20000):
    for value, bound in [(max_archive_bytes,MAX_ARCHIVE), (max_uncompressed_bytes,MAX_EXPANDED), (max_members,20000)]:
        require(type(value) is int and 0 < value <= bound, 'invalid image decode bounds')
    require(isinstance(inspection,dict) and isinstance(inspection.get('RootFS'),dict) and isinstance(inspection.get('Config'),dict), 'invalid image inspection shape')
    require(len(raw) <= max_archive_bytes and inspection['Os'] == 'linux' and inspection['Architecture'] == 'amd64', 'image extent/platform mismatch')
    image_id = inspection['Id']
    require(isinstance(image_id,str) and re.fullmatch('sha256:[0-9a-f]{64}', image_id), 'invalid image identity')
    budget = dict(headers=0, limit=max_members)
    try:
        outer, members = tar_members(raw, budget)
        with outer:
            def descriptor_blob(desc, limit=MAX_JSON):
                require(isinstance(desc,dict), 'invalid descriptor object')
                digest, size = desc['digest'], desc['size']
                require(isinstance(digest,str) and re.fullmatch('sha256:[0-9a-f]{64}', digest) and type(size) is int and 0 <= size <= limit, 'invalid image descriptor')
                data = read_member(outer, members, 'blobs/sha256/'+digest[7:], limit)
                require(len(data) == size and sha(data) == digest, 'image descriptor digest/size mismatch')
                return data
            if 'index.json' in members:
                root = document(read_member(outer, members, 'index.json', MAX_JSON))
                require(isinstance(root,dict) and root.get('schemaVersion')==2 and root.get('mediaType')==INDEX and
                        isinstance(root.get('manifests'),list) and 0<len(root['manifests'])<=128 and
                        all(isinstance(d,dict) for d in root['manifests']), 'invalid root index shape')
                roots = [d for d in root['manifests'] if d['digest'] == image_id]
                # Classic Docker storage identifies an image by config digest,
                # while its OCI export root still describes the manifest/index.
                # Only a single export root is allowed in that case, and the
                # selected config must prove identity below; never guess by tag.
                config_identity = not roots
                require(len(roots) == 1 or (config_identity and len(root['manifests']) == 1),
                        'export root does not uniquely identify inspected image')
                desc, visited = (root['manifests'][0] if config_identity else roots[0]), set()
                for _ in range(4):
                    require(desc['digest'] not in visited, 'cyclic image index')
                    visited.add(desc['digest'])
                    value = document(descriptor_blob(desc))
                    require(isinstance(value,dict), 'invalid index/manifest object')
                    require(type(value['schemaVersion']) is int and value['schemaVersion'] == 2, 'unsupported OCI schema')
                    require(value['mediaType'] == desc['mediaType'], 'descriptor/content media type mismatch')
                    if desc['mediaType'] == MANIFEST: break
                    require(desc['mediaType'] == INDEX and isinstance(value.get('manifests'),list) and len(value['manifests']) <= 128 and
                            all(isinstance(d,dict) and isinstance(d.get('platform',{}),dict) for d in value['manifests']), 'unsupported image index')
                    candidates = [d for d in value['manifests'] if (d.get('platform') or {}).get('os') == 'linux' and
                                  d['platform'].get('architecture') == 'amd64' and d['platform'].get('variant', 'v1') == 'v1']
                    require(len(candidates) == 1, 'ambiguous/missing runtime platform')
                    desc = candidates[0]
                else: raise BinaryProvenanceError('image index depth exceeds bound')
                require(desc['mediaType'] == MANIFEST and isinstance(value.get('config'),dict) and
                        value['config']['mediaType'] == CONFIG, 'unsupported runtime manifest/config')
                config_data = descriptor_blob(value['config'])
                config_id, manifest_id = value['config']['digest'], desc['digest']
                require(not config_identity or config_id == image_id, 'export config does not identify inspected image')
                require(isinstance(value.get('layers'),list) and 0 < len(value['layers']) <= 128 and
                        all(isinstance(l,dict) for l in value['layers']), 'image layer count bound')
                layers = value['layers']
                for layer in layers:
                    require(layer['mediaType'] in (LAYER, LAYER+'+gzip'), 'unsupported layer compression')
                layer_refs = layers
                def read_layer(reference, remaining):
                    compressed = reference['mediaType'].endswith('+gzip')
                    return descriptor_blob(reference,max_archive_bytes if compressed else remaining), compressed
            else:
                manifests = document(read_member(outer, members, 'manifest.json', MAX_JSON))
                require(isinstance(manifests, list) and len(manifests) == 1, 'ambiguous legacy image export')
                selected = manifests[0]
                config_data = read_member(outer, members, selected['Config'], MAX_JSON)
                config_id, manifest_id = sha(config_data), None
                require(config_id == image_id and isinstance(selected.get('Layers'),list) and
                        0 < len(selected['Layers']) <= 128 and all(isinstance(n,str) for n in selected['Layers']), 'legacy config/image mismatch')
                layer_refs = selected['Layers']
                def read_layer(reference, remaining):
                    return read_member(outer,members,reference,remaining), False
            config = document(config_data)
            require(isinstance(config,dict) and isinstance(config.get('rootfs'),dict) and
                    isinstance(config.get('config',{}),dict) and isinstance(config['rootfs'].get('diff_ids'),list), 'invalid image config shape')
            diff_ids = config['rootfs']['diff_ids']
            require(config['os'] == 'linux' and config['architecture'] == 'amd64' and config['rootfs']['type'] == 'layers' and
                    diff_ids == inspection['RootFS']['Layers'] and len(diff_ids) == len(layer_refs) and
                    config.get('config', {}).get('Labels') == inspection['Config'].get('Labels'), 'inspected config/diff ID mismatch')
            binaries, total = {}, 0
            for reference, diff in zip(layer_refs, diff_ids):
                encoded, compressed = read_layer(reference,max_uncompressed_bytes-total)
                if compressed:
                    with gzip.GzipFile(fileobj=io.BytesIO(encoded)) as source:
                        layer = source.read(max_uncompressed_bytes-total+1)
                else: layer = encoded
                total += len(layer)
                require(total <= max_uncompressed_bytes and sha(layer) == diff, 'layer expansion/DiffID mismatch')
                stream, entries = tar_members(layer, budget)
                with stream:
                    additions, deletes, opaque = {}, set(), False
                    for name, member in entries.items():
                        if name == '.wh..wh..opq':
                            require(member.isfile() and member.size == 0, 'invalid opaque whiteout'); opaque = True
                        elif name.startswith('.wh.') and name[4:] in TARGETS:
                            require(member.isfile() and member.size == 0, 'invalid binary whiteout'); deletes.add(name[4:])
                        elif name in TARGETS:
                            require(member.isfile() and member.mode & 0o111, 'nonregular/nonexecutable binary target')
                            additions[name] = read_member(stream, entries, name, MAX_BINARY)
                    if opaque: binaries.clear()
                    for target in deletes: binaries.pop(target, None)
                    binaries.update(additions)
            require(set(binaries) == set(TARGETS), 'missing final image binary')
            return dict(image_id=image_id, config_id=config_id, manifest_id=manifest_id, binaries=binaries,
                        archive_sha256=sha(raw)[7:], expanded_bytes=total, layer_count=len(layer_refs),
                        config=config, attestation_verified=False)
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError, tarfile.TarError) as error:
        if isinstance(error, BinaryProvenanceError): raise
        raise BinaryProvenanceError('invalid bounded image export') from error


def file_digest(path, limit):
    digest, size = hashlib.sha256(), 0
    with source_file(path) as source:
        while data := source.read(65536):
            size += len(data); require(size <= limit, 'binary provenance payload exceeds bound')
            digest.update(data)
    return digest.hexdigest()


def capture_binaries(build_evidence, output, *, context, go='go'):
    build_evidence, output = Path(build_evidence).absolute(), Path(output).absolute()
    require(not output.exists(), 'binary provenance output exists')
    require(isinstance(context, str) and re.fullmatch('[A-Za-z0-9_.-]{1,128}', context), 'explicit image context required')
    proof_path = build_evidence/'build-provenance.json'
    build = bounded_document(proof_path, 8 << 20)
    require(build['status'] == 'built' and build['kind'] == 'committed_build_provenance' and
            build['schema_version'] == 1 and build['protocol_version'] == 2 and build['source_dirty'] is False and
            build['research_results'] is False and build['context'] == context, 'unsupported committed build proof')
    require(not (build_evidence/'build-failure.json').exists(), 'failed build cannot bind binaries')
    for name, digest in build['artifact_sha256'].items():
        require(isinstance(name, str) and re.fullmatch('[A-Za-z0-9_.-]+', name) and
                isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest), 'unsafe build payload reference')
        require(file_digest(build_evidence/name, MAX_ARCHIVE) == digest, 'build proof payload mismatch')
    build_hash = file_digest(proof_path, 8 << 20)
    image_id = build['image_id']
    require(re.fullmatch('sha256:[0-9a-f]{64}', image_id), 'invalid built image identity')
    decoder = shutil.which(go)
    require(decoder is not None, 'Go metadata decoder unavailable')
    output.mkdir(mode=0o700, exist_ok=False)
    try:
        base = ['docker', '--context', context]
        def daemon():
            return document(bounded_command(base+['info', '--format', '{{json .ID}}'])[0])
        require(daemon() == build['daemon_id'], 'binary capture daemon mismatch')
        before, _ = bounded_command(base+['image','inspect',image_id])
        before_records = document(before)
        require(isinstance(before_records,list) and len(before_records)==1, 'ambiguous inspected binary image')
        inspected = before_records[0]
        require(inspected['Id'] == image_id and inspected['Config']['Labels']['org.opencontainers.image.revision'] == build['commit'] and
                inspected['Config']['Labels']['dev.arr.source_inventory_sha256'] == build['source_inventory_sha256'], 'image/build binding mismatch')
        retain_stream(output, 'image-inspect-before.json', before)
        archive, _ = bounded_command(base+['image','save',image_id], timeout=120, max_stdout=MAX_ARCHIVE)
        retain_stream(output, 'image.tar', archive)
        parsed = parse_image_export(archive, inspected)
        decoder_version, _ = bounded_command([decoder,'version'])
        retain_stream(output, 'go-decoder-version.txt', decoder_version)
        decoder_hash = file_digest(Path(decoder), MAX_ARCHIVE)
        binaries = {}
        for role, data in parsed['binaries'].items():
            # Read ELF metadata only; these saved bytes are never executed.
            require(len(data)>=20 and data[:7]==b'\x7fELF\x02\x01\x01' and data[18:20]==b'\x3e\x00', 'binary is not Linux amd64 ELF')
            retain_stream(output, role, data)
            raw_info, _ = bounded_command([decoder,'version','-m','-json',str(output/role)])
            value = verify_buildinfo(document(raw_info),role,build['requested_go_version'])
            retain_stream(output,role+'.buildinfo.json',raw_info)
            binaries[role] = dict(bytes=len(data),sha256=sha(data)[7:],buildinfo=value)
        after, _ = bounded_command(base+['image','inspect',image_id])
        after_records = document(after)
        require(isinstance(after_records,list) and len(after_records)==1 and
                all(after_records[0][key] == inspected[key] for key in ('Id','Os','Architecture','RootFS','Config')) and
                daemon() == build['daemon_id'], 'image/daemon changed during metadata capture')
        require(file_digest(proof_path,8<<20)==build_hash, 'build proof changed during capture')
        retain_stream(output,'image-inspect-after.json',after)
        files = ['image.tar','image-inspect-before.json','image-inspect-after.json','go-decoder-version.txt']
        files += [name for role in TARGETS for name in (role,role+'.buildinfo.json')]
        hashes = {name:file_digest(output/name,MAX_ARCHIVE) for name in files}
        report = dict(schema_version=1,protocol_version=2,kind='image_binary_provenance',status='captured',
                      research_results=False,h1_eligible=False,h2_eligible=False,source_verified=False,runtime_verified=False,
                      resource_verified=False,precision_verified=False,compiler_verified=True,
                      image_id=image_id,commit=build['commit'],context=context,daemon_id=build['daemon_id'],
                      platform='linux/amd64',build_provenance_sha256=build_hash,config_id=parsed['config_id'],
                      manifest_id=parsed['manifest_id'],archive_sha256=parsed['archive_sha256'],
                      layer_count=parsed['layer_count'],expanded_bytes=parsed['expanded_bytes'],attestation_verified=False,
                      binaries=binaries,decoder_sha256=decoder_hash,decoder_version=decoder_version.decode('utf-8').strip(),
                      captured_at_utc=datetime.now(timezone.utc).isoformat(),artifact_sha256=hashes)
        save_document(output/'binary-provenance.json',report)
        return report
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError) as error:
        save_document(output/'binary-failure.json',dict(schema_version=1,protocol_version=2,
                      kind='image_binary_provenance_failure',status='failed',research_results=False,
                      image_id=image_id,compiler_verified=False,reason='binary_capture_contract_or_io_failed'))
        if isinstance(error,BinaryProvenanceError): raise
        raise BinaryProvenanceError('binary metadata capture failed; evidence retained') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-evidence',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--context',required=True)
    parser.add_argument('--go',default='go')
    args = parser.parse_args()
    print(json.dumps(capture_binaries(args.build_evidence,args.output,context=args.context,go=args.go),sort_keys=True,ensure_ascii=False))


if __name__=='__main__':
    try: main()
    except (ProvenanceError,OSError,ValueError,KeyError,TypeError,UnicodeError,RecursionError):
        print('image-binary-provenance: IO/contract/budget failure',file=sys.stderr)
        raise SystemExit(1)
