# Webuddhist-Skills

The shared skills of WeBuddhist. [`README.md`](README.md) says how the repository is organised, and
[`CATALOG.md`](CATALOG.md) lists every skill. Run `python3 tools/build-catalog.py` after you add or change one.

## Library API

The library API is at `https://library.webuddhist.com/api`. Before you write or change code that calls it, read its
guide: https://library.webuddhist.com/api/llms.txt.

[`library-upload`](rails/library-upload/SKILL.md) is the tool that sends a vault to the library. Other skills for vaults
use its client, environments and API keys, and don't bring their own.

## Tests

```
pip install pyyaml requests
python3 -m unittest discover tests
```

They use a library in memory ([`tests/support.py`](tests/support.py)), and never send anything.
