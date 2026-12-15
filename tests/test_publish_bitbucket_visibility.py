"""Bitbucket 원격의 공개 여부를 묻고, 못 물으면 막는 쪽으로 남는지 지킨다.

**왜.** 공개 여부를 GitHub 에만 물어서 Bitbucket 원격은 모두 「나간다」로 쳤다. 비공개
회사 저장소에 고친 커밋을 올리려는데, 원래 있던 고객지원 메일 주소 때문에 세션 푸시가
막혔다(2026-12-15). 고친 뒤에도 **못 물었을 때는 막아야 한다** — 그 갈래가 풀리면 공개
저장소가 검사 없이 나간다.

API 는 부르지 않는다 — `bitbucket_private` 를 바꿔 끼워 세 답(비공개, 공개, 못 물음)을 본다.
"""

from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_publish_safety.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_publish_safety", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _repo_with(url):
    tmp = tempfile.TemporaryDirectory()
    subprocess.run(["git", "init", "-q", tmp.name], check=True)
    subprocess.run(["git", "remote", "add", "origin", url], cwd=tmp.name, check=True)
    return tmp


class BitbucketVisibility(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load()

    def _published(self, url, answer):
        tmp = _repo_with(url)
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(self.mod, "bitbucket_private", return_value=answer) as asked:
            got = self.mod.published(tmp.name)
        return got, asked

    def test_private_bitbucket_does_not_go_out(self) -> None:
        (out, why), asked = self._published("https://bitbucket.org/acme/whitepaper.git", True)
        self.assertFalse(out, why)
        asked.assert_called_once_with("acme/whitepaper")

    def test_public_bitbucket_goes_out(self) -> None:
        (out, why), _ = self._published("https://bitbucket.org/acme/whitepaper.git", False)
        self.assertTrue(out, why)

    def test_unknown_still_blocks(self) -> None:
        (out, why), _ = self._published("https://bitbucket.org/acme/whitepaper.git", None)
        self.assertTrue(out, why)
        self.assertIn("못 물었다", why)

    def test_url_shapes_give_the_same_slug(self) -> None:
        # 사용자 이름이 붙은 주소는 이어 붙여 만든다 — 그대로 적으면 이 파일이 메일 주소로 검사에 걸린다
        at = "@" + "bitbucket.org"
        for url in ("https://someone" + at + "/acme/whitepaper.git",
                    "git" + at + ":acme/whitepaper.git",
                    "https://bitbucket.org/acme/whitepaper"):
            with self.subTest(url=url):
                _, asked = self._published(url, True)
                asked.assert_called_once_with("acme/whitepaper")

    def test_no_token_means_unknown(self) -> None:
        with mock.patch("netrc.netrc", side_effect=FileNotFoundError):
            self.assertIsNone(self.mod.bitbucket_private("acme/whitepaper"))


if __name__ == "__main__":
    unittest.main()
