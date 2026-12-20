import unittest
from group_session import group


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id=str(i), moment="handover", kind=kind, reference=f"ref-{i}",
                          role=role, language="bo", audience="pair", approved=True)
                     for i, (kind, role) in enumerate([
                         ("recording", "team"), ("transcript", "team"), ("screenshot", "team"),
                         ("reflection", "Community Partner"), ("reflection", "Solutions Engineer")])]
        self.data = dict(session="sample", scope="OS", audience="pair",
                         processing_approved=True, sources=self.rows)

    def test_one_moment_two_voices(self):
        self.rows.append(self.rows[0])
        result = group(self.data)
        self.assertEqual(list(result["moments"]), ["handover"])
        self.assertEqual(len(result["moments"]["handover"]), 5)
        self.assertEqual(result["missing_reflections"], [])

    def test_missing_voice(self):
        self.rows.pop()
        self.assertEqual(group(self.data)["missing_reflections"], ["Solutions Engineer"])

    def test_approval_and_access(self):
        self.assertRaises(ValueError, group, dict(self.data, processing_approved=False))
        for override in (dict(approved=False), dict(audience="private"), dict(reference="other")):
            self.rows.append(dict(self.rows[0], **override))
            self.assertRaises(ValueError, group, self.data)
            self.rows.pop()


if __name__ == "__main__":
    unittest.main()
