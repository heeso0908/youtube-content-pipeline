"""pytest 공통 설정.

저장소 루트를 sys.path 에 추가해 `import src...` 가 어디서 실행하든 동작하도록 한다.
(컨테이너에서는 PYTHONPATH=/opt/airflow 로도 해결되지만, 로컬 실행 편의를 위해 이중 보장)
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
