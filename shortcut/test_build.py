import unittest

from build import universal


class ShortcutURLs(unittest.TestCase):
    def test_create_uses_same_url_as_read_check(self):
        actions = [a["WFWorkflowActionParameters"] for a in universal()["WFWorkflowActions"]]
        address = next(a["UUID"] for a in actions if a.get("CustomOutputName") == "飞书记录地址")
        post, = [a["WFURL"] for a in actions if a.get("WFHTTPMethod") == "POST"]
        self.assertEqual(post.get("WFSerializationType"), "WFTextTokenString")
        self.assertEqual(post["Value"]["string"], "\uFFFC")
        for action in actions:
            if "WFURL" in action:
                ref = action["WFURL"]["Value"]["attachmentsByRange"]["{0, 1}"]
                self.assertEqual(ref["Type"], "ActionOutput")
                self.assertEqual(ref["OutputUUID"], address)
