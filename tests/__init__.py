"""GogaPet 开发期检查脚本。

显式做成常规包（带 __init__.py）——否则 site-packages 里若存在同名的 `tests`
包，`python -m tests.check_blend` 会被那个包抢先解析，出现 "No module named"。
"""
