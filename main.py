"""未安装包时的便捷启动入口：python main.py serve|demo"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from product_query_agent.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
