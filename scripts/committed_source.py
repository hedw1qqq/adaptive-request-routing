"""Stdlib-only committed snapshot checks, shared by app and SDK source readers."""
import hashlib
import re

from scripts.artifact_retention import source_file
from scripts.build_provenance import bounded_document, git_command, tree_entries, source_inventory, require


def verify_committed_source(repo,root,build):
    require(build['source_dirty'] is False and build['source_kind']=='git_commit_snapshot' and
            isinstance(build['commit'],str) and re.fullmatch('[0-9a-f]{40}',build['commit']), 'uncommitted source proof')
    commit=build['commit']
    require(git_command(repo,'rev-parse','--verify',commit+'^{commit}').decode('ascii').strip()==commit,'source commit unresolved')
    entries=tree_entries(git_command(repo,'ls-tree','-rlz',commit),2000,64<<20)
    require([{k:e[k] for k in ('path','mode','blob','bytes')} for e in build['source_files']]==entries,'source Git tree mismatch')
    require(source_inventory(root/'source',build['source_files'])==build['source_inventory_sha256'],'source inventory mismatch')
    for entry in entries:
        digest=hashlib.sha1(b'blob '+str(entry['bytes']).encode()+b'\x00',usedforsecurity=False)
        with source_file(root/'source'/entry['path']) as source:
            while chunk:=source.read(65536): digest.update(chunk)
        require(digest.hexdigest()==entry['blob'],'source bytes differ from Git object')
    snapshot=bounded_document(root/'snapshot-provenance.json',8<<20)
    require(snapshot['status']=='prepared' and snapshot['image_id'] is None and all(snapshot[key]==build[key] for key in
            ('schema_version','protocol_version','kind','research_results','commit','source_kind','source_dirty','source_files',
             'source_inventory_sha256','source_tar_sha256')),'snapshot/build source mismatch')
    require(build['artifact_sha256']['source.tar']==build['source_tar_sha256'],'source archive binding mismatch')
