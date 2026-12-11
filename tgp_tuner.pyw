"""NVIDIA Laptop TGP Tuner. No arguments: open the window. With arguments: command line (see --help)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script folder

if __name__ == "__main__":
    if len(sys.argv) > 1:
        from tgptuner.cli import main
        raise SystemExit(main())
    from tgptuner.gui import main
    main()
