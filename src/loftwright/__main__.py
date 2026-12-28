"""Allow ``python -m loftwright`` to run the JSON CLI bridge."""

from loftwright.cli import main

raise SystemExit(main())
