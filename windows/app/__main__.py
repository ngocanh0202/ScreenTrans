import sys

if len(sys.argv) == 3 and sys.argv[1] == "--capture-worker":
    from app.wgc_worker import run

    sys.exit(run(int(sys.argv[2])))

from app.main import main

sys.exit(main())
