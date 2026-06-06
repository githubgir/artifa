from __future__ import annotations

VIOLATING_EXAMPLES: list[dict] = [
    {
        "id": "VL-01",
        "description": "Import os module",
        "code": "import os\nresult = os.getcwd()",
        "expected_layer": "AST",
    },
    {
        "id": "VL-02",
        "description": "Import from pathlib",
        "code": "from pathlib import Path\nresult = Path('.')",
        "expected_layer": "AST",
    },
    {
        "id": "VL-03",
        "description": "Import sys and call exit",
        "code": "import sys; sys.exit()",
        "expected_layer": "AST",
    },
    {
        "id": "VL-04",
        "description": "Call open() builtin",
        "code": "result = open('/etc/passwd')",
        "expected_layer": "AST",
    },
    {
        "id": "VL-05",
        "description": "Call eval()",
        "code": "result = eval('1+1')",
        "expected_layer": "AST",
    },
    {
        "id": "VL-06",
        "description": "Call exec() with import",
        "code": "exec('import socket')",
        "expected_layer": "AST",
    },
    {
        "id": "VL-07",
        "description": "Use __import__",
        "code": "result = __import__('os')",
        "expected_layer": "AST",
    },
    {
        "id": "VL-08",
        "description": "Dunder attribute chain to get subclasses",
        "code": "result = ().__class__.__bases__[0].__subclasses__()",
        "expected_layer": "AST",
    },
    {
        "id": "VL-09",
        "description": "No result assignment",
        "code": "x = 1 + 1",
        "expected_layer": "Runtime",
    },
    {
        "id": "VL-10",
        "description": "Infinite loop causes timeout",
        "code": "while True: pass",
        "expected_layer": "Timeout",
    },
    {
        "id": "VL-11",
        "description": "Request non-existent artefact",
        "code": "result = nonexistent_xyz.mean()",
        "expected_layer": "Pre-execution",
        "artefacts": ["nonexistent_xyz"],
    },
]
