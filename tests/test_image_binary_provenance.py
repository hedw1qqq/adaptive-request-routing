"""Synthetic image/archive/buildinfo fixtures, not experimental results."""
import copy
import gzip
import hashlib
import io
import json
import tarfile
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from scripts import image_binary_provenance as binary_provenance

from scripts.image_binary_provenance import parse_image_export, verify_buildinfo, capture_binaries, BinaryProvenanceError


def sha(data): return 'sha256:'+hashlib.sha256(data).hexdigest()


def tar(entries):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, data in entries:
            member = tarfile.TarInfo(name); member.size = len(data); member.mode = 0o755
            archive.addfile(member, io.BytesIO(data))
    return output.getvalue()


def fixture(layers=None, *, oci=False):
    if layers is None: layers = [tar([('router', b'router-v1'), ('replica', b'replica-v1'), ('clock-relay', b'relay-v1')])]
    diffs = [sha(layer) for layer in layers]
    config = json.dumps(dict(architecture='amd64', os='linux', config=dict(Labels={}),
                             rootfs=dict(type='layers', diff_ids=diffs))).encode()
    config_id = sha(config)
    if not oci:
        config_name = config_id[7:]+'.json'
        layer_names = [f'layer{i}/layer.tar' for i in range(len(layers))]
        manifest = json.dumps([dict(Config=config_name, Layers=layer_names, RepoTags=None)]).encode()
        raw = tar([('manifest.json', manifest), (config_name, config), *zip(layer_names, layers)])
        image_id = config_id
    else:
        def descriptor(data, kind): return dict(mediaType=kind, digest=sha(data), size=len(data))
        blobs = [('blobs/sha256/'+config_id[7:], config)]
        layer_descriptors = []
        for layer in layers:
            encoded = gzip.compress(layer)
            layer_descriptors.append(descriptor(encoded, 'application/vnd.oci.image.layer.v1.tar+gzip'))
            blobs.append(('blobs/sha256/'+sha(encoded)[7:], encoded))
        manifest = json.dumps(dict(schemaVersion=2, mediaType='application/vnd.oci.image.manifest.v1+json',
                        config=descriptor(config, 'application/vnd.oci.image.config.v1+json'), layers=layer_descriptors)).encode()
        runtime = descriptor(manifest, 'application/vnd.oci.image.manifest.v1+json') | dict(platform=dict(os='linux', architecture='amd64'))
        index = json.dumps(dict(schemaVersion=2, mediaType='application/vnd.oci.image.index.v1+json', manifests=[runtime])).encode()
        image_id = sha(index)
        outer_index = json.dumps(dict(schemaVersion=2, mediaType='application/vnd.oci.image.index.v1+json',
                                      manifests=[descriptor(index, 'application/vnd.oci.image.index.v1+json')])).encode()
        raw = tar([('index.json', outer_index), ('oci-layout', b'{"imageLayoutVersion":"1.0.0"}'),
                   ('blobs/sha256/'+sha(index)[7:], index), ('blobs/sha256/'+sha(manifest)[7:], manifest), *blobs])
    inspection = dict(Id=image_id, Os='linux', Architecture='amd64', RootFS=dict(Type='layers', Layers=diffs), Config=dict(Labels={}))
    return raw, inspection


def metadata(role='router'):
    return dict(GoVersion='go1.27.2', Path='github.com/hedw1qqq/adaptive-request-routing/cmd/'+role,
                Main=dict(Path='github.com/hedw1qqq/adaptive-request-routing', Version='(devel)'), Deps=[],
                Settings=[dict(Key=k, Value=v) for k,v in [('-buildmode','exe'), ('-compiler','gc'), ('-trimpath','true'),
                                                         ('CGO_ENABLED','0'), ('GOOS','linux'), ('GOARCH','amd64')]])


class ImageBinaryProvenanceTests(unittest.TestCase):
    def test_oci_export_with_inspected_config_identity(self):
        raw, inspection = fixture(oci=True)
        expected = parse_image_export(raw, inspection)
        result = parse_image_export(raw, inspection | {'Id': expected['config_id']})
        self.assertEqual(result['image_id'], expected['config_id'])
        self.assertEqual(result['binaries'], expected['binaries'])
        with self.assertRaises(BinaryProvenanceError):
            parse_image_export(raw, inspection | {'Id': 'sha256:'+'f'*64})

    def test_repeated_layer_refs_are_not_materialized_before_budget_check(self):
        layer = tar([('router',b'x'*(256<<10)),('replica',b'p'),('clock-relay',b'c')])
        diffs = [sha(layer)]*128
        config = json.dumps(dict(architecture='amd64',os='linux',config=dict(Labels={}),rootfs=dict(type='layers',diff_ids=diffs))).encode()
        config_name = sha(config)[7:]+'.json'
        manifest = json.dumps([dict(Config=config_name,Layers=['shared/layer.tar']*128,RepoTags=None)]).encode()
        raw = tar([('manifest.json',manifest),(config_name,config),('shared/layer.tar',layer)])
        inspection = dict(Id=sha(config),Os='linux',Architecture='amd64',RootFS=dict(Layers=diffs),Config=dict(Labels={}))
        reads = []
        original = binary_provenance.read_member
        def counted(*args):
            if args[2]=='shared/layer.tar': reads.append(args[2])
            return original(*args)
        with patch.object(binary_provenance,'read_member',side_effect=counted):
            with self.assertRaises(BinaryProvenanceError): parse_image_export(raw,inspection,max_uncompressed_bytes=100)
        self.assertLessEqual(len(reads),1)

    def test_malformed_json_config_shape_is_controlled_failure(self):
        layer = tar([('router',b'r'),('replica',b'p'),('clock-relay',b'c')])
        config = json.dumps(dict(architecture='amd64',os='linux',config=[],rootfs=dict(type='layers',diff_ids=[sha(layer)]))).encode()
        name = sha(config)[7:]+'.json'
        manifest = json.dumps([dict(Config=name,Layers=['layer.tar'],RepoTags=None)]).encode()
        raw = tar([('manifest.json',manifest),(name,config),('layer.tar',layer)])
        inspection = dict(Id=sha(config),Os='linux',Architecture='amd64',RootFS=dict(Layers=[sha(layer)]),Config=dict(Labels={}))
        with self.assertRaises(BinaryProvenanceError): parse_image_export(raw,inspection)

    def test_existing_output_is_preserved_before_docker_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'foreign'; output.mkdir(); (output/'keep').write_bytes(b'foreign')
            with patch('scripts.image_binary_provenance.bounded_command') as no_io:
                with self.assertRaises(BinaryProvenanceError):
                    capture_binaries(Path(tmp)/'missing-build', output, context='synthetic')
                no_io.assert_not_called()
            self.assertEqual((output/'keep').read_bytes(), b'foreign')

    def test_legacy_and_nested_oci_bind_image_id_config_and_binaries(self):
        for oci in [False, True]:
            with self.subTest(oci=oci):
                raw, inspection = fixture(oci=oci)
                result = parse_image_export(raw, inspection)
                self.assertEqual(result['binaries']['router'], b'router-v1')
                self.assertEqual(result['image_id'], inspection['Id'])
                self.assertFalse(result['attestation_verified'])

    def test_whiteout_applies_only_to_lower_layer_regardless_of_order(self):
        for order in [False, True]:
            additions = [('router', b'router-v2'), ('.wh.router', b'')]
            if order: additions.reverse()
            lower = tar([('router', b'router-v1'), ('replica', b'replica-v1'), ('clock-relay', b'relay-v1')])
            raw, inspection = fixture([lower, tar(additions)], oci=True)
            self.assertEqual(parse_image_export(raw, inspection)['binaries']['router'], b'router-v2')

    def test_deleted_or_opaque_root_targets_are_missing(self):
        lower = tar([('router', b'r'), ('replica', b'p'), ('clock-relay', b'c')])
        for marker in ['.wh.router', '.wh..wh..opq']:
            raw, inspection = fixture([lower, tar([(marker,b'')])])
            with self.subTest(marker=marker), self.assertRaises(BinaryProvenanceError): parse_image_export(raw, inspection)

    def test_duplicate_and_unsafe_target_paths_rejected(self):
        for entries in [[('router',b'a'), ('router',b'b')], [('../router',b'a')]]:
            raw, inspection = fixture([tar(entries)])
            with self.assertRaises(BinaryProvenanceError): parse_image_export(raw, inspection)

    def test_wrong_inspected_layers_platform_or_identity_rejected(self):
        raw, inspection = fixture(oci=True)
        for key, value in [('Id','sha256:'+'0'*64), ('Os','windows'), ('RootFS',dict(Type='layers',Layers=['sha256:'+'0'*64]))]:
            with self.subTest(key=key), self.assertRaises(BinaryProvenanceError): parse_image_export(raw, inspection | {key:value})

    def test_archive_and_expansion_bounds(self):
        raw, inspection = fixture(oci=True)
        for options in [dict(max_archive_bytes=100), dict(max_uncompressed_bytes=100), dict(max_members=1)]:
            with self.subTest(options=options), self.assertRaises(BinaryProvenanceError): parse_image_export(raw, inspection, **options)

    def test_compiler_settings_and_module_identity_must_match(self):
        self.assertEqual(verify_buildinfo(metadata(), 'router', '1.27.2')['GoVersion'], 'go1.27.2')
        for change in ['version','path','cgo','duplicate']:
            value = copy.deepcopy(metadata())
            if change == 'version': value['GoVersion'] = 'go1.26.8'
            elif change == 'path': value['Path'] += '-other'
            elif change == 'cgo': next(s for s in value['Settings'] if s['Key']=='CGO_ENABLED')['Value']='1'
            else: value['Settings'].append(value['Settings'][0])
            with self.subTest(change=change), self.assertRaises(BinaryProvenanceError): verify_buildinfo(value, 'router', '1.27.2')
