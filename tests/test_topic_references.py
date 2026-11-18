import tempfile
import unittest
from pathlib import Path
from backend.store import Store
from backend.library import Library

class TopicReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.library=Library(Store(self.tmp.name))
        self.topic=self.library.save({'title':'HBM','purpose':'Scality; memory','sources':[]})

    def test_explicit_reference_is_not_captured_source_evidence_and_survives_topic_save(self):
        ref={'key':'session:one','url':'/chat?sid=chat-1-100','title':'Earlier work','reason':'Related topic'}
        saved=self.library.reference({'id':self.topic['id'],'reference':ref})
        self.assertEqual(saved['references'][0]['evidence_level'],'reference_only_content_not_read')
        self.assertEqual(saved['sources'],[])
        saved=self.library.save({'id':saved['id'],'title':'HBM revised'})
        self.assertEqual(len(saved['references']),1)
        saved=self.library.reference({'id':saved['id'],'reference':ref})
        self.assertEqual(len(saved['references']),1)
        removed=self.library.reference({'id':saved['id'],'reference':ref,'remove':True})
        self.assertEqual(removed['references'],[])
        self.assertEqual(removed['sources'],[])

    def test_invalid_links_and_other_accounts_cannot_modify_topic(self):
        for url in ('javascript:alert(1)','//evil.test','/var/local/private/file','https://user:secret@example.org','/chat\\evil'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.library.reference({'id':self.topic['id'],'reference':{'key':'bad','url':url}})
        other=Library(Store(Path(self.tmp.name)/'other'))
        with self.assertRaises(ValueError):
            other.reference({'id':self.topic['id'],'reference':{'key':'one','url':'/chat?sid=one'}})
