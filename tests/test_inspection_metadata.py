import unittest
from scripts.runtime_collection import inspection_metadata,collection_keys


class InspectionMetadataTests(unittest.TestCase):
    def test_legacy_and_optional_complete_group(self):
        self.assertIsNone(inspection_metadata({'existing':1}))
        collection_keys({'existing':1},'existing')
        meta=dict(inspection_transport='pinned_local_engine_api_v1',inspection_api='1.51',inspection_endpoint_sha256='a'*64)
        self.assertEqual(inspection_metadata(meta),meta)
        collection_keys(meta|dict(existing=1),'existing')
        for bad in [meta|dict(inspection_api='1.52'),meta|dict(inspection_transport='cli_fallback'),meta|dict(inspection_endpoint_sha256=None),
                    {k:v for k,v in meta.items() if k!='inspection_api'}]:
            with self.assertRaises(ValueError):collection_keys(bad|dict(existing=1),'existing')
        with self.assertRaises(ValueError):collection_keys(meta|dict(existing=1,arbitrary='extra'),'existing')
