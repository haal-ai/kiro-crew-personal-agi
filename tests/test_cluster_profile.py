import tempfile
import unittest
from pathlib import Path
from backend.store import Store
from backend.brain import Brain


class ClusterProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.brain=Brain(Store(Path(self.tmp.name)))
        self.brain.capture({'items':[{'key':'method','title':'Team process','text':'Review requests with a human before publishing.'}]})
        self.batch=self.brain.model_input()

    def payload(self,kind):
        return {'clusters':[{'key':'method','title':'Review process','summary':'Human review before publication.','subject_type':kind,'parent_key':None,'item_ids':[self.batch[0]['id']]}],'links':[],'summary':'Classified review method.','gaps':[]}

    def test_topic_classification_is_versioned_with_summary(self):
        self.brain.apply_analysis(self.payload('process'),self.batch)
        self.assertEqual(self.brain.state()['clusters'][0]['subject_type'],'process')
        self.brain.apply_analysis(self.payload('operations'),self.batch)
        cluster=self.brain.state()['clusters'][0]
        self.assertEqual(cluster['subject_type'],'operations')
        self.assertEqual(cluster['history'][-1]['subject_type'],'process')

    def test_invalid_classification_cannot_mutate_the_graph(self):
        with self.assertRaisesRegex(ValueError,'subject type'):
            self.brain.apply_analysis(self.payload('verified truth'),self.batch)
        self.assertEqual(self.brain.state()['clusters'],[])
