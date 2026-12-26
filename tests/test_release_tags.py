from unittest import TestCase
from unittest.mock import patch

from scripts import publish_releases


class ReleaseTests(TestCase):
    def test_three_and_four_part_versions_sort_numerically(self):
        tags = "v1.19.1 v1.19.0.10 v1.19.0 v1.19.0.2 v1.19.0.1-rc1 v1.19 v1.19.0.1.2"
        with patch.object(publish_releases, "output", return_value="\n".join(tags.split())):
            self.assertEqual([tag for tag, _, _ in publish_releases.plan()],
                             ["v1.19.0", "v1.19.0.2", "v1.19.0.10", "v1.19.1"])
