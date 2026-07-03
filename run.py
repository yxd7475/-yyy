"""入口：python run.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.app import main

if __name__ == "__main__":
    main()
