from __future__ import annotations

import uuid
from pathlib import Path

import pytest


@pytest.fixture
def work_tmp() -> Path:
    """仓库内的独立测试临时目录，避免受限环境下系统 TEMP 的 ACL 问题。"""

    path = Path(__file__).resolve().parents[1] / ".test-work" / uuid.uuid4().hex[:12]
    path.mkdir(parents=True, exist_ok=False)
    return path
